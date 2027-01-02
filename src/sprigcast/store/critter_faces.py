"""Critter Faces: face filters of our own that follow your face on the webcam (user 2026-12-23: "is it possible to
create a snapchat plugin that tracks your face and turn on filters like snapchat?"). Our own name; the art is ours, the fruit
modelled after the real ones (tools/critter_art/models/fruit_model.py).

Add Critter Faces (+ → Plugins → Critter Faces) to the blooms it should show on: it gets its own sprig filling the
canvas, on top, and stays see-through. Pick a filter and it sits on your face, turning and tilting with your head:

    Critters     Sloth Face, Bunny, Bear Cub, Fox, Kitty, Lion
    Face Paint   Sugar Skull, Butterfly, Heart Freckles, Sparkle Glow
    Wear         Sunset Shades, Round Specs, Heart Eyes, Grand Mustache, Royal Crown, Marigold Crown, Neon Horns, Leaf Mask,
                 Big Beard, Pink Bob, Party Curls, Astronaut
    Holidays     Santa Hat, Reindeer, Witch Hat, Toadstool Hat
    Fruit        the fruit you become: Banana, Apple, Lemon, Lime, Pear, Pomegranate, Kiwi, Onion, Tomato, Strawberry,
                 Carrot, Broccoli, Pineapple
    Face Shapes  your own face reshaped: Big Eyes, Tiny Face, Wide Grin (the engine's face_warp, while drawn.WARP)
    Reactions    nothing worn, your face sets them off: Rainbow Mouth (open wide), Spark Brows (raise them), Heart Blink
    Characters   more to become, like the fruit: Pumpkin Head, Snowman, Potato, Egg

Filter Gallery (right-click the leaf > Open the Gallery, or its settings; user 2026-12-24: "set it up like a store or
similar that show how it looks the name tapping enables and disables", "also a preview window"): every filter as a
picture with its name. A tap puts it on, right away; another tap takes it off. The Preview is your own camera as it's on
air, or a made-up person while there's no camera to show (app/face_filters_window.py).

Beauty (user 2026-12-24: "yes any") goes with any filter but the fruit: Soft Skin (smoother skin), Fresh (and clearer
eyes, less shadow under them, a little glow) and Glam (and lipstick, blush and a winged liner), with a Strength. It never
makes skin lighter: your skin keeps its own colour, and the makeup has its own shades for deep skin. The engine does it
(core/drawn.py face_beauty, while drawn.BEAUTY) on the camera's picture before the camera leaf's own color filters, so a
camera with a strong color look won't quite match the touched-up skin.

How they're made (user 2026-12-23: "this need a deep dive rework and research on face filters"):
- Face paint (Sloth Face, Bunny, Bear Cub, Fox) is painted on a face map and stretched by the engine over the 468
  points the face finder tracks, so it sits on your own eyes, nose and mouth and bends when you talk or smile. It takes
  your face's own light and shadow, measured against your face's average, so it reads the same on every skin.
- Ears grow from the top of your head and bounce a little; hats, specs and masks are worn at your eyes.
- Fruit ("turn the streamer into the fruit", "a floating banana"): a plain colour, or your own room without you, covers
  your camera, the fruit floats where you were, whole and matte, and your own eyes, brows and mouth go on it, so it
  talks and blinks as you do. It follows, tilts, turns and nods with your head (user 2026-12-24: "model every fruit
  for more freedom": each is a 3D model, pictured turned up to 60 degrees either way and nodding up and down).
- Every filter reacts: talking, opening wide or blinking sets something off (a yawn of Zs, a carrot to munch, a roar,
  swirling leaves, petals and a butterfly, a glint, floating hearts, glowing spores, fireflies, a burst of sparkles).
- Steady: a One Euro filter keeps the filter still while you hold still and quick when you move.

Skin (user 2026-12-23: "got to be considerate about skin color"): opaque paint only (nothing see-through that only
shows on light skin); lines on the skin (the Bunny's whiskers) are dark on light skin and cream on deep skin, picked
from the skin the camera sees; your own eyes and mouth always show, with an ink ring round the eyes.

    Cameras              the cameras it's worn on: any, or the ones picked (the horizontal and the vertical one, say)
    Filter               the one on now (None: off)
    Beauty               None, Soft Skin, Fresh, Glam, Rosy, Bold Lip, Smoky Eye, Sunkissed, Groomed or Stubble, with its
                         Strength (70%)
    Behind the Fruit     Black, Green, Blue, or My Room (the room behind you, a soft guess where the camera never saw it)
    Chat Can Pick        viewers type !face <name> (or !face for the list) for Leaves (the Chat Bot's points)
    Each Pick Costs      Leaves a pick costs (200)
    Reward to Type a Filter  a channel point reward from Tools → Rewards (one that asks for text): the viewer types a
                         filter's name, or anything else for a surprise
    Filter Rewards       a filter with a reward of its own, one a row: redeemed, that filter goes on
    A Pick Lasts         how long a viewer's pick stays before yours comes back (30 s)
    Wait Between Picks   (10 s)
    Size                 (100%)
    Moving Extras        the reactions and ear bounces (on)

Faces come from SprigCast's own face finder (render/native_faces.py), which looks at the camera only while a filter
is on (with the face mesh only for paint and fruit). With no webcam, or nobody in view, the filter waits, and fades
out half a second after a face is lost. The face paint and the fruit are drawn by the engine (core/drawn.py face_paint,
face_parts and hide_person, while drawn.FACES): without it, paint filters show their ears and fruit waits, as the leaf
says.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import math
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import art_packs, community
from sprigcast.chat.feed import FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, painted
from sprigcast.events import EVENTS

try:
    from sprigcast.core import worn
except ImportError:  # a SprigCast from before filters were worn on the camera
    worn = None

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_faces", "name": "Critter Faces", "version": 88, "adds": "Tool",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "sign_in": False,  # (Petal 12-31) those are for viewer picks: the filters need only a webcam
          "works_with": "A webcam sprig (pick it in the settings)",
          "needs": ("A webcam", "SprigCast's new engine",
                    "Channel points, the Chat Bot's Leaves or TikTok gifts for viewer picks (optional)"),
          "about": "Face filters of our own that follow your face: critters, hats, shades, beauty looks and talking fruit.",
          "new": "An On switch on its card: off, nothing is worn and chat can't pick. "
                 "Filters stay on a moving head, as bright as your room, in every bloom your webcam is in. "
                 "Before: you picked None to turn it off. "
                 "Before: they trailed, looked pasted on, and only showed in the bloom on air."}

KIND = "critter_faces"
W, H = 1920, 1080
GALLERY = (
    ("Critters", (("sloth", "Sloth Face"), ("bunny", "Bunny"), ("bear", "Bear Cub"), ("fox", "Fox"), ("cat", "Kitty"),
                  ("lion", "Lion"))),
    ("Face Paint", (("skull", "Sugar Skull"), ("butterfly", "Butterfly"), ("love", "Heart Freckles"),
                    ("sparkle", "Sparkle Glow"))),
    ("Wear", (("shades", "Sunset Shades"), ("glasses", "Round Specs"), ("hearts", "Heart Eyes"),
              ("stache", "Grand Mustache"), ("crown", "Royal Crown"), ("flowers", "Marigold Crown"),
              ("horns", "Neon Horns"), ("mask", "Leaf Mask"), ("beard", "Big Beard"),
              ("wigpink", "Pink Bob"), ("wigcurly", "Party Curls"), ("astronaut", "Astronaut"))),
    ("Holidays", (("santa", "Santa Hat"), ("reindeer", "Reindeer"), ("witch", "Witch Hat"), ("mushroom", "Toadstool Hat"))),
    ("Fruit", (("banana", "Banana"), ("apple", "Apple"), ("lemon", "Lemon"), ("lime", "Lime"), ("pear", "Pear"),
               ("pomegranate", "Pomegranate"), ("kiwi", "Kiwi"), ("onion", "Onion"), ("tomato", "Tomato"),
               ("strawberry", "Strawberry"), ("carrot", "Carrot"), ("broccoli", "Broccoli"), ("pineapple", "Pineapple"))),
    # your own face, reshaped (the engine's face_warp, while drawn.WARP). No slimming: these are for fun
    ("Face Shapes", (("bigeyes", "Big Eyes"), ("tiny", "Tiny Face"), ("grin", "Wide Grin"))),
    # nothing worn: what your face does sets them off (user 2026-12-24: "the more filters")
    ("Reactions", (("rainbow", "Rainbow Mouth"), ("sparks", "Spark Brows"), ("blinks", "Heart Blink"))),
    # more things to become, built and shown the way the fruit are
    ("Characters", (("pumpkin", "Pumpkin Head"), ("snowman", "Snowman"), ("potato", "Potato"), ("egg", "Egg"))))
FILTERS = tuple(pair for _title, pairs in GALLERY for pair in pairs)
# Beauty goes with any filter but the fruit. user 2026-12-24: "add a few more beauty related ones, also female looking ones
# along with males": after the three touch-ups, makeup looks (Rosy, Bold Lip, Smoky Eye, Sunkissed) and grooming ones
# (Groomed: fuller brows and a little shape; Stubble). Nobody's told which is for whom: anyone wears any.
BEAUTY = (("soft", "Soft Skin"), ("fresh", "Fresh"), ("glam", "Glam"), ("rosy", "Rosy"), ("bold", "Bold Lip"), ("smoky", "Smoky Eye"),
          ("sunkissed", "Sunkissed"), ("groomed", "Groomed"), ("stubble", "Stubble"))
TOUCH = {"soft": {"smooth": 1.0}, "fresh": {"smooth": 1.0, "eyes": 1.0, "under": 1.0, "glow": 1.0}}
MAKEUP = ("glam", "rosy", "bold", "smoky", "sunkissed", "groomed", "stubble")  # a touch-up, and makeup on the face map over it
TOUCH.update(dict.fromkeys(MAKEUP, TOUCH["fresh"]))
TOUCH["sunkissed"] = {"smooth": 0.8, "eyes": 0.6, "under": 0.8, "glow": 1.0}
TOUCH["groomed"] = {"smooth": 0.7, "eyes": 0.8, "under": 1.0, "glow": 0.3}
TOUCH["stubble"] = {"smooth": 0.5, "eyes": 0.6, "under": 0.8}
NAMES = dict(FILTERS)
SHAPES = tuple(key for key, _ in dict(GALLERY)["Face Shapes"])
REACTIONS = tuple(key for key, _ in dict(GALLERY)["Reactions"])  # they need the mouth, the eyes and the brows: the mesh
FRUIT = tuple(key for title in ("Fruit", "Characters") for key, _ in dict(GALLERY)[title])
DEEP = {"bunny", *MAKEUP}  # what sits on bare skin: a copy in colours that show on deep skin ("<name>@deep")
DEEP_BELOW = 0.5          # the finder's "skin" (cheek lightness) below this takes the cream lines
LIGHT_ABOVE = 0.57        # ...until it's well past it: on the line, whiskers went black and white by turns (2027-01-02)
HOLD_S, FADE_S = 0.1, 0.12  # a lost face: the filter stays for a look the finder missed, then fades. Short: the finder
# hands out only faces it sees now, so one that stops coming is gone (the user, 2026-12-25: "leaves a ghost ... a mirage")
MOST_FACES = 2
# Following a face: how much each look is steadied (One Euro: slowest cut-off in Hz, how much faster it lets go as
# the face speeds up, the speed's own cut-off), and how far the face is led on by its speed: this share of the time
# since the camera saw it, at most LEAD_MOST seconds
STEADY = (3.0, 0.08, 8.0)
LEAD, LEAD_MOST = 1.0, 0.1
# (the user's first real camera test, 2026-12-27: on a fast move the mask "jumps off my face then blows up on the
# screen") leading is for a steady move between two looks, never a guess at where a lost face went: the whole face is
# led as one piece (each point by its own speed swelled it), by no more than LEAD_FAR of its width, and not at all once
# the finder has stopped sending looks (GONE_S). A look that lands SNAP face widths away is a new place to start from,
# not a move to glide through; one whose head is suddenly ODD times bigger or smaller is the finder's slip on a blurred
# picture, and is passed over once.
# (2026-12-28, measured on the user's webcam frames slid about at 15 and 30 looks a second: the filter sits about 40%
# closer to a moving head than with 0.8, 0.06, a 2.5 Hz speed cut-off and 0.1, 0.1 here. At 15 looks a second a look is
# often older than 0.1 s before the next one, so the lead was dropped and taken up again: the filter jumped back and
# forth.) (2027-01-01, a real face mesh tilted, turned and moved by a script, 15 and 30 looks a second: the speed's
# cut-off up from 5 Hz, as a head that turns back was led on the old way.) A face moving slower than LEAD_FROM of its width a second is led less, so holding still stays still.
LEAD_FAR, GONE_S, LEAD_FROM, SNAP, ODD = 0.3, 0.2, 0.3, 0.6, 1.35
# (2027-01-01) and turned on by how fast it turns: by LEAD_TURN radians at most, less below SPIN_FROM radians a second
LEAD_TURN, SPIN_FROM = 0.25, 0.5
# (2027-01-02, "tightened up", "use less resource when triggered") The engine holds the camera's picture back a moment
# (core/worn.py shown()), so its face has mostly been looked at by the time it shows: the face is then drawn where it is in
# that very picture, between the looks either side of it, and led on only past the newest. LOOKS_KEPT of them are kept.
LOOKS_KEPT = 5
# A head held still is looked at less: under STIR of its width a second, mouth too, for CALM_S seconds. Looks a second.
STIR, CALM_S = 0.25, 0.6
NO_FACE_S = 3.0  # no face for this long: the Filter Gallery says so
LOOKS_MOVING, LOOKS_CALM, LOOKS_NONE = 20, 8, 6  # the last: no face in the picture for MISSING_S
MISSING_S = 2.0
OLD_S = 0.2  # a face whose picture is older than this starts no filter
TURN_MOST = {"banana": 20, "carrot": 35}  # degrees a fruit turns at most, where it has no room for a face further round
FRUIT_SWAP_S = 0.0  # a fruit's next turn or nod is there at once: even a short fade showed as a second fruit (2026-12-27)
SAY_S = 3.0  # the log hears a change (filter on, face found, face gone) at most this often
MODS = {"moderator", "broadcaster", "owner"}



def _art_folder() -> Path:
    return art_packs.folder("critter_faces")


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


# The pictures (tools/critter_art/models/face_filters.py, fruit_model.py, packed by face_pack.py) ----------------

class _Art:
    """faces.json and the pictures it names (QImages, sent to the graphics card once by their keys). A picture is read
    the first time it's drawn and let go once nothing has drawn it for a while (user 2026-12-24: "to make this lighter":
    one fruit is 19 pictures, about 8 MB read in, and every filter tried used to stay until SprigCast closed)."""

    KEEP_S = 20.0

    def __init__(self):
        self._info: dict | None = None
        self._images: dict[str, Any] = {}
        self._used: dict[str, float] = {}
        self._tidied = 0.0

    def tidy(self, now: float | None = None) -> int:
        """Lets go of the pictures nothing has drawn for KEEP_S. -> how many. Cheap: looks once every few seconds."""
        now = time.monotonic() if now is None else now
        if now - self._tidied < 5.0:
            return 0
        self._tidied = now
        old = [file for file, at in self._used.items() if now - at > self.KEEP_S]
        for file in old:
            self._images.pop(file, None)
            del self._used[file]
        for key in [key for key, (_, at) in _DIMS.items() if now - at > self.KEEP_S]:
            del _DIMS[key]
        return len(old)

    def info(self) -> dict:
        if self._info is None:
            try:
                self._info = json.loads((_art_folder() / "faces.json").read_text("utf-8"))
            except (OSError, ValueError):
                log.info("critter faces: its pictures aren't there")
                self._info = {}
        return self._info

    def image(self, file: str):
        if file not in self._images:
            from PySide6.QtGui import QImage

            image = QImage(str(_art_folder() / file))
            self._images[file] = None if image.isNull() else image
        self._used[file] = time.monotonic()
        return self._images[file]


ARTWORK = _Art()


def _here(pack: str) -> None:
    """The filters' pictures were downloaded: what was looked for before is looked for again."""
    if pack == "critter_faces":
        ARTWORK._info = None
        ARTWORK._images.clear()


art_packs.on_ready(_here)


# Extras: small pictures painted once ---------------------------------------------------------------------------

_SPRITES: dict[str, Any] = {}
INK = "#3a2418"


def sprite(name: str):
    """A small extra (a Z, a leaf, a heart...) painted once at 96 px, with an ink outline."""
    if name in _SPRITES:
        return _SPRITES[name]
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QImage,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
        QRadialGradient,
    )

    s = 96
    image = QImage(s, s, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(INK), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    kind, _, colour = name.partition(":")
    try:
        if kind == "z":
            font = QFont("Nunito")
            font.setWeight(QFont.Weight.Black)
            font.setPixelSize(84)
            path = QPainterPath()
            path.addText(22, 80, font, "Z")
            p.setPen(QPen(QColor("#2a1e46"), 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
            p.fillPath(path, QColor("#8a7ad8"))
        elif kind == "leaf":
            path = QPainterPath(QPointF(48, 6))
            path.cubicTo(QPointF(86, 30), QPointF(80, 70), QPointF(48, 90))
            path.cubicTo(QPointF(16, 70), QPointF(10, 30), QPointF(48, 6))
            p.setPen(pen)
            p.setBrush(QColor(colour))
            p.drawPath(path)
            p.setPen(QPen(QColor(INK), 3))
            p.drawLine(QPointF(48, 14), QPointF(48, 84))
        elif kind == "heart":
            path = QPainterPath(QPointF(48, 86))
            path.cubicTo(QPointF(4, 56), QPointF(6, 10), QPointF(48, 28))
            path.cubicTo(QPointF(90, 10), QPointF(92, 56), QPointF(48, 86))
            p.setPen(pen)
            p.setBrush(QColor("#ff6f9c"))
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 200))
            p.drawEllipse(QRectF(24, 26, 16, 12))
        elif kind == "star":
            path = QPainterPath()
            for i in range(10):
                r = 42 if i % 2 == 0 else 18
                a = i * math.pi / 5
                pt = QPointF(48 + r * math.sin(a), 50 - r * math.cos(a))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            path.closeSubpath()
            p.setPen(QPen(QColor("#6a4a14"), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(QColor("#ffe37a"))
            p.drawPath(path)
        elif kind == "glow":
            g = QRadialGradient(QPointF(48, 48), 46)
            c = QColor(colour)
            g.setColorAt(0.0, QColor(255, 255, 240, 255))
            g.setColorAt(0.22, QColor(c.red(), c.green(), c.blue(), 240))
            g.setColorAt(0.5, QColor(c.red(), c.green(), c.blue(), 90))
            g.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(QRectF(2, 2, 92, 92))
        elif kind == "rainbow":  # a row of Rainbow Mouth's stream: its colours side by side, soft at the edges
            for y in range(24, 72):
                line = QLinearGradient(QPointF(4, 0), QPointF(92, 0))
                most = 235 * math.sin(math.pi * (y - 23.5) / 48)
                for i, one in enumerate(RAINBOW):
                    c = QColor(one)
                    c.setAlpha(round(most))
                    line.setColorAt(0.08 + i * 0.168, c)
                for end, one in ((0.0, RAINBOW[0]), (1.0, RAINBOW[-1])):
                    c = QColor(one)
                    c.setAlpha(0)
                    line.setColorAt(end, c)
                p.fillRect(QRectF(0, y, s, 1), line)
        elif kind == "glint":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 235))
            p.drawRoundedRect(QRectF(38, 4, 20, 88), 10, 10)
        elif kind == "roar":
            p.setPen(QPen(QColor("#2a1a14"), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(10, 48), QPointF(86, 48))
        elif kind == "carrot":
            path = QPainterPath(QPointF(30, 40))
            path.lineTo(QPointF(92, 88))
            path.lineTo(QPointF(42, 26))
            path.closeSubpath()
            p.setPen(pen)
            p.setBrush(QColor("#ff8a26"))
            p.drawPath(path)
            p.setBrush(QColor("#5aae48"))
            for dx, dy in ((-22, -6), (-14, -20), (0, -24)):
                p.drawEllipse(QRectF(30 + dx, 26 + dy, 16, 26))
        elif kind == "wing":
            p.setPen(pen)
            p.setBrush(QColor(colour or "#ffb11f"))
            p.drawEllipse(QRectF(8, 16, 38, 50))
            p.drawEllipse(QRectF(50, 16, 38, 50))
            p.setBrush(QColor(INK))
            p.drawRoundedRect(QRectF(44, 18, 8, 60), 4, 4)
        elif kind == "snow":
            p.setPen(QPen(QColor(120, 150, 190, 150), 5))
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QRectF(8, 8, 80, 80))
        elif kind == "petal":
            p.setPen(QPen(QColor("#8a4a10"), 4))
            p.setBrush(QColor(colour))
            p.drawEllipse(QRectF(30, 14, 36, 68))
    finally:
        p.end()
    _SPRITES[name] = image
    return image


# Following a face ------------------------------------------------------------------------------------------------
# With the face mesh (468 points, faces.want(detail=True)) the head's frame comes from the mesh itself: the top of the
# face (point 10), the chin (152), the sides (234, 454) and the eyes' rings. Without it (an engine that doesn't send
# the mesh yet), from the finder's top, chin and eyes. Steadied with a One Euro filter: still when you hold still,
# quick when you move (no wobble, no lag).

TOP, CHIN, LEFT_SIDE, RIGHT_SIDE = 10, 152, 234, 454
# the stiff part of the face on a level head looking at the camera (x right, y down, z away; the face map's own model,
# in its units: about 15 from ear to ear), and the middle of the top of that head
HEAD_AT = (10, 151, 9, 8, 168, 6, 197, 195, 5, 4, 33, 133, 362, 263, 70, 105, 107, 336, 334, 300, 234, 454, 127, 356, 93,
           323, 116, 345, 50, 280, 67, 297, 109, 338, 21, 251, 162, 389)
HEAD_IS = ((0.00, -8.26, -4.48), (0.00, -6.55, -5.03), (0.00, -4.89, -5.39), (0.00, -4.02, -5.28), (0.00, -3.27, -5.24), (0.00, -2.47, -5.79), (0.00, -1.73, -6.32), (0.00, -1.06, -6.77), (0.00, -0.37, -7.24), (0.00, 0.46, -7.59), (-4.45, -2.66, -3.17), (-1.86, -2.59, -3.76), (1.86, -2.59, -3.76), (4.45, -2.66, -3.17), (-5.72, -4.25, -2.83), (-3.99, -5.11, -4.47), (-1.40, -5.01, -5.32), (1.40, -5.01, -5.32), (3.99, -5.11, -4.47), (5.72, -4.25, -2.83), (-7.66, -0.67, 2.44), (7.66, -0.67, 2.44), (-7.74, -2.36, 2.01), (7.74, -2.36, 2.01), (-7.54, 1.05, 2.43), (7.54, 1.05, 2.43), (-6.47, -0.94, -1.69), (6.47, -0.94, -1.69), (-4.77, 0.70, -3.53), (4.77, 0.70, -3.53), (-3.52, -8.01, -3.73), (3.52, -8.01, -3.73), (-1.89, -8.24, -4.27), (1.89, -8.24, -4.27), (-7.09, -5.43, -0.10), (7.09, -5.43, -0.10), (-7.56, -4.11, 0.99), (7.56, -4.11, 0.99))  # noqa: E501
HEAD_TOP = (0.0, -8.26, 5.5)
SKULL = ((0.0, -3.5), (7.8, 7.0))  # the round of that head above the face: its middle, and how far it goes across and up
HEAD_TALL = 17.3  # from the top of its forehead to its chin
# ears grow on that skull, this share of the way out from its top that they were drawn on a head of fur: a round one (this
# much as wide as it's tall) out at the side, a tall one nearer the top (the user's Bear: "way too close at the top of the
# head"). Set into the head, not on its outline: one tilted or turned then shows no gap under them (2027-01-02)
EAR_ROUND, EAR_OUT, EAR_OUT_ROUND, EAR_Z = 0.85, 0.8, 0.97, 1.5
EAR_SINK = 0.42  # a wide ear's foot is hollow, more the further down the side it grows: that much lower, so its corners touch too
MANE_Z, EYES_Z = 1.0, -3.4  # how far back a mane goes round that head, and its eyes
LEVEL, TALL_IN_GAPS, WIDE_IN_GAPS = 9.0, 2.4, 2.14  # a level head on the mesh: its forehead that many degrees nearer than its chin; a face, in eye gaps
LEFT_EYE = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)
RIGHT_EYE = (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466)
BROWS, CORNERS = (105, 105, 66, 334, 334, 296), (133, 33, 133, 362, 263, 362)  # how high the brows are, point to point
BROW_RINGS = (70, 63, 105, 66, 107, 55, 65, 52, 53, 46, 300, 293, 334, 296, 336, 285, 295, 282, 283, 276)
LIPS = (61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185)

ON_FRUIT = (*BROW_RINGS, *LEFT_EYE, *RIGHT_EYE, *LIPS)  # what of a face is shown on a fruit


class OneEuro:
    """The One Euro filter (Casiez, Roussel and Vogel, 2012) over an array of numbers."""

    def __init__(self, min_cut: float = 1.2, beta: float = 0.02, d_cut: float = 1.0):
        self.min_cut, self.beta, self.d_cut = min_cut, beta, d_cut
        self.x = self.dx = self.raw = None
        self.t = 0.0

    @staticmethod
    def _a(cut: float, dt: float) -> float:
        r = 2 * math.pi * cut * dt
        return r / (r + 1)

    def __call__(self, x: np.ndarray, t: float) -> np.ndarray:
        x = np.asarray(x, np.float32)
        if self.x is None or self.x.shape != x.shape:
            self.x, self.dx, self.raw, self.t = x, np.zeros_like(x), x, t
            return x
        dt = max(1e-3, t - self.t)
        self.t = t
        self.dx = self.dx + self._a(self.d_cut, dt) * ((x - self.raw) / dt - self.dx)
        self.raw = x  # (the speed from look to look: from the steadied place it read a third too fast)
        r = 2 * math.pi * (self.min_cut + self.beta * np.abs(self.dx)) * dt  # quicker the faster it moves
        self.x = self.x + (r / (r + 1)) * (x - self.x)
        return self.x


class Look:
    """One face as the filter follows it: where its head is (top, up, right, face height and width, eyes, mouth),
    its mesh when there is one, how open the mouth is, blinks, and how light the skin is."""

    def __init__(self):
        self.points = OneEuro(*STEADY)
        self.mesh_f = OneEuro(*STEADY)
        self.mesh: np.ndarray | None = None
        self.v: dict[str, Any] = {}
        self.seen = float("-inf")
        self.looks: list[tuple] = []  # the last LOOKS_KEPT looks: (when the camera saw it, its steadied mesh)
        self.stirred = float("-inf")  # when the head or the mouth last moved
        self.fruit: tuple | None = None  # the fruit picture shown: (fruit, nod, turn, file, the file before, since)
        self.started = 0.0
        self.when = 0.0  # when the face last taken was seen by the camera (its "time"), and when it reached here
        self.looked = 0.0
        self.stamp = None  # the "time" of the look last taken
        self.at, self.wide = np.zeros(2), 1.0  # where that look's face was and how wide, as the finder gave it
        self.passed = False  # the look before was passed over as the finder's slip
        self.skipped: dict | None = None  # ...and which it was
        self.plain: tuple = (1.0, np.zeros(2))  # without a mesh: the head's width and how far back its middle is
        self.blink_at = float("-inf")
        self.lids: float | None = None  # how open the eyes usually are on this face, and whether they're shut now
        self.shut = False
        self.brows: float | None = None  # how high the brows usually rest on this face
        self.brow_up = 0.0  # how far they're raised now, 0 to 1
        self.pour = 0.0  # how far a wide open mouth has set its reaction going, 0 to 1
        self.wide_open = False
        self.moved_at = float("-inf")  # when expressions() last ran
        self.live: dict = {}  # the face for what's drawn with the camera's own picture: where it is now (see follow)
        self.roll_speed = 0.0
        self.ear_lag = 0.0
        self.deep = False  # whether it took the lines made for deep skin last time
        self.misses, self.told = [], None  # how far off a moving face was led, for the log
        self.face: dict = {}
        self.yaw = 0.0  # degrees, to the right of the picture
        self.bow = 0.0  # degrees, the head bent forward
        self.shows = (1.0, 1.0)  # how much of the head's width and height shows, turned and bowed

    def follow(self, face: dict, now: float, w: int, h: int, at: float | None = None) -> None:
        """Take a face from the finder. Called every frame; the finder looks 10 to 30 times a second, so the same face
        comes several times. Each look is steadied once, and between looks (and to make up for the time the finder
        took) the face is led on by its own speed, so the filter doesn't trail a moving head (the user on a real
        webcam, 2026-12-25: "the filters do not sit on my face right like it struggles to align"). at: when the camera took the picture
        being shown, where the engine holds pictures back (core/worn.py shown()): the face is put where it is in that one."""
        stamp = face.get("time")
        timed = isinstance(stamp, (int, float))
        # a new look: another face from the finder, or the same one looked at again (its time moved on). The same look
        # handed over again is never one, however long ago it was: it can't bring a faded filter back.
        same = bool(self.v) and face is self.face and (not timed or stamp == self.stamp)
        fresh = not same and (not self.v or now - self.seen > HOLD_S + FADE_S)
        new = not same
        if face is self.skipped and not fresh:  # the look passed over, handed over again
            new = False
        mesh = face.get("mesh")
        meshed = bool(mesh) and len(mesh) == 468
        raw = np.array([(p[0] * w, p[1] * h, p[2] * w) for p in mesh], np.float32) if new and meshed else None
        if new and not fresh:
            centre, wide = self._measure(face, raw, w, h)
            far = float(np.linalg.norm(centre - self.at)) > SNAP * max(1.0, self.wide)
            odd = not (1 / ODD < wide / max(1.0, self.wide) < ODD)
            if odd and not self.passed and now - self.looked < 0.25:
                self.passed, self.skipped = True, face  # the finder's slip: passed over (a second like it is believed)
                new, raw = False, None
            elif far or odd:  # somewhere else: start again from there, with no glide and no fade-in
                self.points, self.mesh_f, self.v = OneEuro(*STEADY), OneEuro(*STEADY), {}
                self.looks.clear()
                self.stirred = now
        if fresh:
            self.looks.clear()
            self.stirred = now
            self.points, self.mesh_f, self.started = OneEuro(*STEADY), OneEuro(*STEADY), now
        if not new and not self.v:
            return
        if new:
            self.face, self.stamp, self.passed, self.skipped = face, stamp if timed else None, False, None
            self.at, self.wide = self._measure(face, raw, w, h)
            self.when = float(stamp) if timed and 0 <= now - stamp < 0.5 else now
            if raw is not None:
                self._missed(raw, now)
                self.mesh_f(raw, self.when)
                self.looks = [*self.looks[1 - LOOKS_KEPT:], (self.when, self.mesh_f.x)]
                pace = np.linalg.norm(self.mesh_f.dx[:, :2], axis=1)
                if max(float(pace[list(HEAD_AT)].mean()), float(pace[list(LIPS)].mean())) > STIR * max(1.0, self.wide):
                    self.stirred = now
                self._lids(raw, now, fresh)
        face = self.face
        mesh = face.get("mesh")
        meshed = bool(mesh) and len(mesh) == 468
        since = (now if at is None else at) - self.when
        lead = 0.0 if since > GONE_S else max(0.0, min(LEAD_MOST, since)) * LEAD
        if meshed:
            m = self._between(at) if since < 0 else None
            if m is None:
                m = _led(self.mesh_f.x, self.mesh_f.dx, lead, max(1.0, self.wide))  # (the whole face, as one piece)
            self.mesh = m
            # The engine takes a reshaped or touched-up face from the camera's newest picture. "local" says where in that
            # picture the face is: where it is now, as `m`, not where the finder saw it a look ago, or a moving head
            # took everything round the face along with it (the user, 2026-12-28: "face shapes are buggy")
            self.live = {**face, "local": {**(face.get("local") or {}), "mesh": self._in_picture(face, m, w, h)}}
            eyes = np.array([m[list(LEFT_EYE), :2].mean(0), m[list(RIGHT_EYE), :2].mean(0)])
            top, chin = m[TOP, :2], m[CHIN, :2]
            width = float(np.linalg.norm(m[RIGHT_SIDE, :2] - m[LEFT_SIDE, :2]))
            broad = float(np.linalg.norm(m[RIGHT_SIDE] - m[LEFT_SIDE]))  # ...and as wide as the head is, turned or not
            mouth = m[list(LIPS), :2].mean(0)
            a, b = sorted((m[LEFT_SIDE], m[RIGHT_SIDE]), key=lambda p: p[0])  # the far side of a turned head is deeper
            self.yaw = math.degrees(math.atan2(float(b[2] - a[2]), max(1.0, float(np.linalg.norm(b[:2] - a[:2])))))
            self.bow = max(-35.0, min(35.0, math.degrees(math.atan2(
                float(m[CHIN][2] - m[TOP][2]), max(1.0, float(np.linalg.norm(chin - top))))) - LEVEL))
            # the head's own axes: ear to ear, chin to crown, and out through the nose
            across = (b - a) / max(1.0, float(np.linalg.norm(b - a)))
            crown = m[TOP] - m[CHIN]
            crown = crown - across * float(crown @ across)
            crown = crown / max(1e-6, float(np.linalg.norm(crown)))
            ahead = np.cross(across, crown)
            # how the whole head sits, from the stiff part of the face (brow, eyes, nose bridge, temples) fitted to a
            # level head. Hats, horns and ears go by this (user 2026-12-27: "a lot of the filters sit weird on my
            # face"): the ear-to-ear line alone read a head tilted 20 degrees as nearly upright, as the ears' own
            # points are guessed under hair and headphones
            turned = head_fit(m)
            self.shows = (1.0, 1.0)
            if turned is None:
                level = math.atan2(float(across[1]), float(across[0]))
                rise = np.array([math.sin(level), -math.cos(level)])
                flat = np.array([math.cos(level), math.sin(level)])
                aside = flat * float(((a + b)[:2] / 2 - top) @ flat) / max(1.0, broad)
                back = aside + rise * float((-ahead[:2] - rise * math.sin(math.radians(LEVEL))) @ rise) * 0.35
            else:
                level, middle, self.shows = turned
                rise = np.array([math.sin(level), -math.cos(level)])
                flat = np.array([math.cos(level), math.sin(level)])
                # the middle of the head, seen from the top of the forehead: it stays as the face turns, and shows
                # above the forehead as the head bows
                back = (flat * float((middle - top) @ flat) + rise * float((middle - top) @ rise) * 0.4) / max(1.0, broad)
            flat = np.concatenate([eyes.ravel(), top, chin, mouth, [width]])  # (steadied already, as the mesh)
        else:
            self.mesh = None
            if new:
                got = [face["eyes"][0], face["eyes"][1], face.get("top"), face.get("chin"), face.get("mouth")]
                (lx, ly), (rx, ry) = got[0], got[1]
                gap = math.hypot((rx - lx) * w, (ry - ly) * h)
                mid = np.array([(lx + rx) / 2 * w, (ly + ry) / 2 * h])
                up0 = np.array([(ry - ly) * h, -(rx - lx) * w]) / max(1e-6, gap)  # 90° from the eye line
                top = np.array(got[2]) * (w, h) if got[2] else mid + up0 * gap * 0.95
                chin = np.array(got[3]) * (w, h) if got[3] else mid - up0 * gap * 1.75
                mouth = np.array(got[4]) * (w, h) if got[4] else mid - up0 * gap * 0.95
                eyes = np.array([[lx * w, ly * h], [rx * w, ry * h]])
                yaw = math.radians(max(-60.0, min(60.0, float(face.get("yaw", 0.0)))))
                width = float(np.linalg.norm(top - chin)) * 0.82 * max(0.5, math.cos(yaw))
                self.plain = (float(np.linalg.norm(top - chin)) * 0.82, np.array([-math.sin(yaw) * 0.3, 0.0]))
                self.points(np.concatenate([eyes.ravel(), top, chin, mouth, [width]]), self.when)
            broad, back = self.plain
            level = None
            step = self.points.dx * lead
            far = float(np.abs(step[:10]).max()) if len(step) else 0.0
            most = LEAD_FAR * max(1.0, self.wide)
            flat = self.points.x + (step * (most / far) if far > most else step)
        eyes, top, chin, mouth, width = flat[:4].reshape(2, 2), flat[4:6], flat[6:8], flat[8:10], float(flat[10])
        up = top - chin
        tall = float(np.linalg.norm(up)) or 1.0
        up = up / tall
        right = np.array([-up[1], up[0]])
        if right @ (eyes[1] - eyes[0]) < 0:
            right = -right
        roll = math.atan2(right[1], right[0])
        if level is None:
            level = roll
        # (with a mesh the tilt and the top of the head are its own, steadied and led on with it. Steadied once more and
        # held between looks, they left ears and hats behind a turning head: the user, 2027-01-01, "still float off")
        if self.v and new:
            self.roll_speed = (roll - self.v["roll"]) / max(1e-3, now - self.looked)
        if new:
            self.looked = now
        known = meshed or face.get("detail") is not False  # (without its mesh the finder's eyes and mouth read 0: shut)
        eo = face.get("eye_open") or (1.0, 1.0)
        if not meshed and known and min(eo) < 0.3 and now - self.blink_at > 0.6:
            self.blink_at = now
        old_open = self.v.get("open", 0.0)
        mouth_open = float(face.get("mouth_open", 0.0)) if known else old_open
        self.v = {"top": top, "chin": chin, "up": up, "right": right, "tall": tall, "wide": width, "eyes": eyes,
                  "mid": eyes.mean(0), "gap": float(np.linalg.norm(eyes[1] - eyes[0])), "mouth": mouth,
                  "roll": roll, "turn": max(0.55, min(1.0, width / (tall * 0.82))),
                  "open": old_open + (mouth_open - old_open) * (0.7 if new else 0.0),
                  "skin": float(face.get("skin", 0.6)), "level": level, "back": back,
                  "broad": broad if not self.v else self.v["broad"] + (broad - self.v["broad"]) * (0.6 if new else 0.0)}
        self._expressions(now)
        if new:  # (2026-12-27) seen when the finder last looked, not when this was last drawn: the same face handed over
            self.seen = now  # again and again after the finder lost it kept the mask up where the face had been

    def _between(self, at: float) -> np.ndarray | None:
        """The face in the picture the camera took at `at`, between the looks either side of it."""
        after = next((i for i, look in enumerate(self.looks) if look[0] >= at), None)
        if after is None:
            return None
        then, there = self.looks[after]
        if after == 0:
            return there
        before, here = self.looks[after - 1]
        return here + (there - here) * ((at - before) / max(1e-6, then - before))

    def _missed(self, raw: np.ndarray, now: float) -> None:
        """For the log: how far from where the finder now sees a moving head it had been led to. A filter that floats
        off shows here, at most once in five minutes."""
        ahead = self.when - self.mesh_f.t
        if self.mesh_f.x is None or not 0 < ahead <= GONE_S:
            return
        stiff, wide = list(HEAD_AT), max(1.0, self.wide)
        if float(np.linalg.norm(np.median(self.mesh_f.dx[stiff], axis=0))) < LEAD_FROM * wide:
            return
        off = _led(self.mesh_f.x, self.mesh_f.dx, min(LEAD_MOST, ahead) * LEAD, wide)[stiff] - raw[stiff]
        self.misses.append((float(np.linalg.norm(off[:, :2], axis=1).mean()) / wide * 100, ahead))
        if len(self.misses) >= 150:  # (five seconds of moving, or more)
            if self.told is None or now - self.told >= 300:
                self.told = now
                far, gaps = zip(*self.misses)
                log.info("critter faces: on a moving head the filter was led to %.0f%% of its width off, %.0f%% at worst "
                         "(%d looks, %.0f a second)", sum(far) / len(far), max(far), len(far), len(gaps) / sum(gaps))
            self.misses.clear()

    @staticmethod
    def _in_picture(face: dict, m: np.ndarray, w: int, h: int) -> np.ndarray:
        """The mesh `m` (in the drawing's pixels) as parts of the camera leaf's own picture, through the leaf's corners."""
        spots = m / np.array([w, h, w], np.float32)
        leaf = face.get("leaf")
        if leaf is not None and len(leaf) == 4:
            a, b, c = (np.array(leaf[i], np.float64) for i in range(3))
            sides = np.column_stack([b - a, c - a])
            if abs(np.linalg.det(sides)) > 1e-9:
                spots[:, :2] = (spots[:, :2] - a) @ np.linalg.inv(sides).T
        return spots

    def _lids(self, raw: np.ndarray, now: float, fresh: bool) -> None:
        """A blink, from the lids as this look saw them (not steadied: a blink is one or two looks long), against how
        open the eyes usually are on this face. The finder's own eye_open is steadied and capped, and stayed at 0.95
        through a real blink (the user's webcam, 2026-12-28)."""
        span = float(np.linalg.norm(raw[263] - raw[33]))
        high = float(np.linalg.norm(raw[159] - raw[145]) + np.linalg.norm(raw[386] - raw[374])) / max(1.0, 2 * span)
        if self.lids is None or fresh:
            self.lids, self.shut = high, False
            return
        part = high / self.lids if self.lids > 0.02 else 1.0
        if self.shut:
            self.shut = part < 0.94
        elif part < 0.87 and abs(self.yaw) < 40:
            self.shut = True
            if now - self.blink_at > 0.3:
                self.blink_at = now
        self.lids += (high - self.lids) * (0.02 if part < 0.92 else 0.1)

    def _expressions(self, now: float) -> None:
        """How far the brows are up and the mouth has set its reaction going. Called every frame, counted by the clock."""
        dt = min(0.1, max(0.0, now - self.moved_at)) if self.moved_at > float("-inf") else 0.0
        self.moved_at = now
        opened = self.v["open"]
        self.wide_open = opened > (0.2 if self.wide_open else 0.28)  # (talking reaches 0.23, the user's webcam)
        self.pour = min(1.0, self.pour + dt / 0.12) if self.wide_open else max(0.0, self.pour - dt / 0.35)
        up = 0.0
        if (m := self.mesh) is not None:
            # to the eyes' corners, never the lids: a blink pulls those down from the brow and set the sparks off. In
            # all three directions, so a nod doesn't read as a raise
            span = max(1.0, float(np.linalg.norm(m[263] - m[33])))
            high = float(np.linalg.norm(m[list(BROWS)] - m[list(CORNERS)], axis=1).mean()) / span
            rest = high if self.brows is None else self.brows
            self.brows = rest = rest + (high - rest) * (1 - math.exp(-dt / (8.0 if high > rest else 0.6)))
            up = max(0.0, min(1.0, (high / max(rest, 0.01) - 1.06) / 0.06))
        ease = 1 - math.exp(-dt / (0.05 if up > self.brow_up else 0.18))
        self.brow_up += (up - self.brow_up) * ease

    @staticmethod
    def _measure(face: dict, raw, w: int, h: int) -> tuple[np.ndarray, float]:
        """Where a look's face is and how wide, as the finder gave it (unsteadied): to tell a jump from a move."""
        if raw is not None:
            return raw[[LEFT_SIDE, RIGHT_SIDE], :2].mean(0), float(np.linalg.norm(raw[RIGHT_SIDE] - raw[LEFT_SIDE]))
        (lx, ly), (rx, ry) = face["eyes"]
        return (np.array([(lx + rx) / 2 * w, (ly + ry) / 2 * h]),
                math.hypot((rx - lx) * w, (ry - ly) * h) * 2.3)

    def fade(self, now: float) -> float:
        lost = now - self.seen
        if lost <= HOLD_S:
            return min(1.0, (now - self.started) / 0.25)
        return max(0.0, 1 - (lost - HOLD_S) / FADE_S)


def _match(looks: dict, faces: list[dict], w: int, h: int, now: float | None = None) -> list:
    """Each face to the look that followed it (by the finder's id, else the nearest). A face the finder lost on a fast
    move comes back under a new id: it takes over the look left without a face, wherever that was, instead of starting
    a second one beside it (the user, 2026-12-27: two lion masks, one fading where the head had been)."""
    # (a face the finder saw a while ago and still hands over is where someone was, not where they are)
    faces = [face for face in faces[:MOST_FACES] if "eyes" in face and not (
        now is not None and isinstance(face.get("time"), (int, float)) and now - face["time"] > OLD_S)]
    out, taken = [], {face.get("id") for face in faces if face.get("id") in looks}
    for face in faces:
        key = face.get("id")
        if key is None:
            (lx, ly), (rx, ry) = face["eyes"]
            at = np.array([(lx + rx) / 2 * w, (ly + ry) / 2 * h])
            near = min(((k, float(np.linalg.norm(lk.v["mid"] - at))) for k, lk in looks.items()
                        if lk.v and k not in taken), key=lambda kv: kv[1], default=None)
            key = near[0] if near and near[1] < 200 else None
        if key is None or key not in looks:
            free = max((k for k in looks if k not in taken), key=lambda k: looks[k].seen, default=None)
            new = key if key is not None else next(f"n{i}" for i in range(len(looks) + 1) if f"n{i}" not in looks)
            if free is not None:
                looks[new] = looks.pop(free)
            key = new
        taken.add(key)
        out.append((key, face))
    return out


# Drawing one filter on one face ----------------------------------------------------------------------------------
# Three kinds (user 2026-12-23, after "it looks weird" and "the alignment is off", "turns the person into the fruit"):
#   paint  face paint on the face map, stretched over the mesh by the engine (it lines up with your own eyes, nose
#          and mouth and bends when you talk), with ears growing from the top of the head
#   props  pictures worn at the eyes: specs, hearts, the crown, the toadstool, the leaf mask, sparkles
#   fruit  you become the fruit: a plain colour or the room behind you covers the camera, the fruit floats where you were, and
#          your own eyes, brows and mouth go on it (live, with soft edges, the skin round them in the fruit's colour)
# Paint and fruit are the engine's (drawn.FACES). Without it, paint filters show their ears only and fruit waits (the
# leaf's status says so).

PAINT = ("sloth", "bunny", "bear", "fox", "cat", "lion", "skull", "butterfly", "love", "beard", "stache")
# worn on the face: laid out on the face map too (user 2026-12-27: "a lot of the filters sit weird on my face and does
# not wrap or form to the face"), so they wrap round the face and turn, tilt and nod with it. Their flat pictures, put on
# at the eyes, are for an engine that can't paint faces and a face with no mesh
ON_FACE = ("shades", "glasses", "hearts", "mask")
# (the user's first real camera test, 2026-12-27: "the beard is just a pic placed over my face it does not lock to my
# mouth and move with it") a beard and a mustache are hair on the face map, stretched over the face like the fur: they
# turn with the head and the lips move in them. What hangs below the chin is a picture hung from the jaw's own points.
JAW = (172, 397)  # the jaw's corners, left and right in the picture
BACKGROUNDS = {"black": (0, 0, 0), "green": (0, 177, 64), "blue": (0, 71, 187)}  # (the usual screen green and blue)
SNUG = {"lion": 0.8, "horns": 0.8, "reindeer": 0.86}  # a mane this much smaller than the head it was cut for: no forehead shows between it and the face
EAR_BOUNCE = {"bunny": 5.0}  # degrees (3 for the others)


def kind_of(name: str) -> str:
    return "paint" if name in PAINT else "fruit" if name in FRUIT else "props"


def engine_can() -> bool:
    """Whether this computer's engine draws on faces (paint, the streamer's own eyes and mouth, the room over them)."""
    return drawn.wanted() and drawn.FACES


def beauty_can() -> bool:
    """Whether this computer's engine touches faces up."""
    return engine_can() and bool(getattr(drawn, "BEAUTY", False))


def _paint(d, name: str, look: Look, opacity: float = 1.0, moved=None) -> None:
    """A picture from the face map stretched over the face (the copy made for deep skin where there is one). moved: the
    face's points where a face shape has put them, so makeup stays on the reshaped face."""
    look.deep = look.v["skin"] < (LIGHT_ABOVE if look.deep else DEEP_BELOW)
    file = ARTWORK.info()["paint"].get(f"{name}@deep" if name in DEEP and look.deep else name)
    if look.mesh is not None and file and engine_can():
        d.face_paint(f"cf:{file}", ARTWORK.image(file), look.live, look.mesh if moved is None else moved, opacity)


def warp_can() -> bool:
    """Whether the engine can reshape a face (core/drawn.py face_warp, while drawn.WARP)."""
    return engine_can() and bool(getattr(drawn, "WARP", False))


def shaped(name: str, points: np.ndarray, gap: float) -> np.ndarray:
    """Where each of the face's 468 points goes for a face shape. Every move fades out smoothly from its middle, which
    is what the engine's warp does well (the engine office, 2026-12-24); a tiny face stays at 0.8 or bigger, because the
    hair and headset keep their own size. tools/critter_art/models/face_person.py does the same for the Preview."""
    moved = np.array(points, np.float32, copy=True)
    flat = points[:, :2]

    def swell(middle, reach, by):
        away = flat - middle
        near = np.clip(1 - (np.linalg.norm(away, axis=1) / reach) ** 2, 0, 1) ** 2
        moved[:, :2] += away * (by * near)[:, None]

    if name == "bigeyes":
        for eye in (LEFT_EYE, RIGHT_EYE):
            swell(flat[list(eye)].mean(0), gap * 0.62, 0.42)
    elif name == "tiny":
        middle = flat[[4, 168, 0]].mean(0)
        moved[:, :2] = middle + (flat - middle) * 0.8
    elif name == "grin":
        up = flat[10] - flat[152]
        up = up / max(1e-6, float(np.linalg.norm(up)))
        for corner, other in ((61, 291), (291, 61)):
            out = flat[corner] - flat[other]
            out = out / max(1e-6, float(np.linalg.norm(out)))
            near = np.clip(1 - (np.linalg.norm(flat - flat[corner], axis=1) / (gap * 0.62)) ** 2, 0, 1) ** 2
            moved[:, :2] += (out * gap * 0.2 + up * gap * 0.11) * near[:, None]
    return moved


def touch_up(d, beauty: str, look: Look, amount: float, shape: str = "") -> None:
    """A beauty look at `amount` (0 to 1), under the filter: the touch-up, and its makeup if it has any. shape: a face
    shape to give the face as well. The two go to the engine in one call when both are on: a touch-up drawn after a
    warp would put the unshaped face back over it."""
    if look.mesh is None:
        return
    moved = shaped(shape, look.mesh, look.v["gap"]) if shape in SHAPES and warp_can() else None
    on = beauty in TOUCH and amount > 0
    if on and beauty_can():
        more = {} if moved is None else {"moved": moved}
        d.face_beauty(look.live, look.mesh, **{k: v * amount for k, v in TOUCH[beauty].items()}, **more)
    elif moved is not None:
        d.face_warp(look.live, look.mesh, moved)
    if on and beauty in MAKEUP:
        _paint(d, beauty, look, amount, moved)


def draw_filter(d, name: str, look: Look, now: float, size: float = 1.0, extras: bool = True,
                preview: bool = False, beauty: str = "", amount: float = 0.7) -> bool:
    """The filter ("" for none) on one face into a Drawn, over its beauty look. False when its pictures aren't there."""
    info = ARTWORK.info()
    if not info or not look.v:
        return False
    fade = look.fade(now)
    if fade <= 0:
        return True
    v, t = look.v, now - look.started
    kind = kind_of(name)
    d.save()
    d.opacity(fade)
    if kind != "fruit":
        touch_up(d, beauty, look, amount, name)
    if kind == "paint":
        _ears(d, name, look, t, size, extras)
        # what hangs from the chin goes under the hair on the face, and the Lion's mane under its painted face: the
        # fur of the face then runs into the mane with no skin between (user 2026-12-27: "sit weird on my face")
        _prop(d, name, look, size, info)
        _paint(d, name, look)
    elif kind == "fruit":
        _fruit(d, name, look, t if extras else 0.0, size, info, preview, t)
    elif name in ON_FACE and look.mesh is not None and engine_can() and name in info["paint"]:
        _paint(d, name, look)
    elif name in ON_FACE and preview and name in info["stand_in"].get("wearing", {}):
        pass  # (the Preview's person already wears it: _stand_in)
    else:
        _prop(d, name, look, size, info)
    if extras and name:
        d.save()
        d.translate(float(v["mid"][0]), float(v["mid"][1]))
        d.rotate(math.degrees(v["roll"]))
        d.scale(v["gap"] * size, v["gap"] * size)  # from here: units of the eye gap, x across, y down the face
        react(d, name, look, t, now, preview, size)
        d.restore()
    d.restore()
    return True


def _image_at(d, key: str, image, at, pivot, k: float, degrees: float, squash: float = 1.0) -> None:
    """A picture scaled by k (across by k * squash), its pivot (its own pixels) put on `at`, turned about it."""
    if image is None:
        return
    d.save()
    d.translate(float(at[0]), float(at[1]))
    d.rotate(degrees)
    d.scale(k * squash, k)
    d.image(key, image, -pivot[0], -pivot[1], image.width(), image.height())
    d.restore()


# A filter in full light on a face in a dim room looks stuck on (the user's Bunny, 2027-01-02), so its pictures are as dim
# as the room: the engine says how light the camera's picture is, lamps and screens left out. What glows by itself
# (sparkles, the rainbow) and makeup, which must show on every skin, stay as they are.
DIM_STEP, DIM_MOST, LIT_AT = 0.06, 0.58, 0.4  # the steps it's taken in; the dimmest; a room this light and lighter: as drawn
_DIMS: dict[tuple, Any] = {}  # (key, dim) -> the picture that dim and when it was last drawn; the newest 10 (ARTWORK.tidy)


def dim_for(room, was: float = 1.0) -> float:
    if room is None or room < 0:
        return 1.0
    want = max(DIM_MOST, min(1.0, 1.0 - (LIT_AT - float(room)) * 1.8))
    return was if abs(want - was) < DIM_STEP * 0.8 else round(1.0 - round((1.0 - want) / DIM_STEP) * DIM_STEP, 3)


def dimmed(d, dim: float) -> None:
    """The pictures of this drawing, that dim."""
    if dim >= 0.999:
        return
    from PySide6.QtGui import QColor, QPainter

    for one in [*d.places, *d.faces]:
        key = one.key or ""
        if one.image is None or not key.startswith("cf:") or key.startswith("cf:x:") or any(f"-{m}" in key for m in MAKEUP):
            continue
        kept, _ = _DIMS.pop((key, dim), (None, 0.0))
        if kept is None:
            kept = one.image.copy()
            p = QPainter(kept)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
            p.fillRect(kept.rect(), QColor(8, 8, 12, round((1.0 - dim) * 255)))
            p.end()
        _DIMS[(key, dim)] = kept, time.monotonic()
        while len(_DIMS) > 10:
            del _DIMS[next(iter(_DIMS))]
        one.image, one.key = kept, f"{key}@{round(dim * 100)}"


def _led(points: np.ndarray, speeds: np.ndarray, lead: float, wide: float) -> np.ndarray:
    """A face's points `lead` seconds on, moved and turned as one solid piece by the speeds of its stiff points (so a
    talking mouth moves nothing else). A slow move is led less, so a head held still stays still."""
    if lead <= 0:
        return points.copy()
    stiff = list(HEAD_AT)
    p, v = points[stiff].astype(np.float64), speeds[stiff].astype(np.float64)
    middle, speed = p.mean(0), v.mean(0)
    arm = p - middle
    inertia = np.eye(3) * (arm ** 2).sum() - arm.T @ arm
    spin = np.linalg.solve(inertia + np.eye(3) * (1e-6 * wide * wide), np.cross(arm, v - speed).sum(0))  # radians a second
    step = speed * lead * min(1.0, float(np.linalg.norm(speed[:2])) / (LEAD_FROM * wide))
    far = float(np.linalg.norm(step[:2]))
    if far > LEAD_FAR * wide:
        step *= LEAD_FAR * wide / far
    rate = float(np.linalg.norm(spin))
    angle = min(LEAD_TURN, rate * lead * min(1.0, rate / SPIN_FROM))
    out = points - middle
    if angle > 1e-4:
        x, y, z = spin / rate
        k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
        out = out @ (np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)).T
    return (out + middle + step).astype(np.float32)


def head_fit(mesh) -> tuple[float, np.ndarray, tuple[float, float]] | None:
    """The head's tilt (radians, in the picture), where the middle of its top is, and how much of its width and height
    still shows (1 facing the camera, less turned or bowed), from the mesh's stiff points fitted to a level head as
    one solid turn, size and place. None when the points don't make a head."""
    points = np.asarray(mesh, np.float64)[list(HEAD_AT)]
    flip = points[HEAD_AT.index(RIGHT_SIDE), 0] < points[HEAD_AT.index(LEFT_SIDE), 0]  # (a mirrored camera)
    if flip:
        points = points * (-1.0, 1.0, 1.0)
    model = np.asarray(HEAD_IS, np.float64)
    pm, mm = points.mean(0), model.mean(0)
    try:
        u, sizes, vt = np.linalg.svd((points - pm).T @ (model - mm))
    except np.linalg.LinAlgError:
        return None
    sign = np.array([1.0, 1.0, 1.0 if np.linalg.det(u @ vt) >= 0 else -1.0])
    turn = (u * sign) @ vt
    size = float((sizes * sign).sum() / max(1e-9, ((model - mm) ** 2).sum()))
    if not math.isfinite(size) or size <= 0:
        return None
    across = turn[:, 0]
    middle = size * (turn @ (np.asarray(HEAD_TOP) - mm)) + pm
    if flip:
        across, middle = across * (-1.0, 1.0, 1.0), middle * (-1.0, 1.0, 1.0)
        across = -across
    shows = (float(np.linalg.norm(turn[:2, 0])), float(np.linalg.norm(turn[:2, 1])))
    return math.atan2(float(across[1]), float(across[0])), middle[:2], shows


def head_pose(mesh):
    """Where a spot of the level head (HEAD_IS's units) is in the picture now: a function of its (x, y, z), or None."""
    points = np.asarray(mesh, np.float64)[list(HEAD_AT)]
    flip = np.array((-1.0, 1.0, 1.0) if points[HEAD_AT.index(RIGHT_SIDE), 0] < points[HEAD_AT.index(LEFT_SIDE), 0]
                    else (1.0, 1.0, 1.0))
    points = points * flip
    model = np.asarray(HEAD_IS, np.float64)
    pm, mm = points.mean(0), model.mean(0)
    try:
        u, sizes, vt = np.linalg.svd((points - pm).T @ (model - mm))
    except np.linalg.LinAlgError:
        return None
    sign = np.array([1.0, 1.0, 1.0 if np.linalg.det(u @ vt) >= 0 else -1.0])
    size = float((sizes * sign).sum() / max(1e-9, ((model - mm) ** 2).sum()))
    if not math.isfinite(size) or size <= 0:
        return None
    turn = (u * sign) @ vt
    # (a mirrored camera: the level head is the same either way round, so only the side is swapped)
    return lambda spot: ((size * (turn @ (np.asarray(spot) * flip - mm)) + pm) * flip)[:2]


def _on_head(look: Look, deep: float = 1.0) -> np.ndarray:
    """Where the middle of the top of the head is: above the point midway between the ears, not above the forehead, which
    goes with the face when it turns (user 2026-12-24: the hats "look offset"). deep: how much it rises as the head bows."""
    v = look.v
    right, up, _ = _head_axes(look)
    return v["top"] + (right * float(v["back"] @ right) + up * float(v["back"] @ up) * deep) * v["broad"]


def _head_axes(look: Look) -> tuple[np.ndarray, np.ndarray, float]:
    """Right and up along the head as it's tilted (measured ear to ear: the line from chin to crown leans further
    than the head does once it's turned or bowed), and that tilt in degrees."""
    level = look.v["level"]
    return np.array([math.cos(level), math.sin(level)]), np.array([math.sin(level), -math.cos(level)]), math.degrees(level)


def ear_spot(ear: dict, size: float = 1.0) -> tuple[float, float, float]:
    """Where on the level head (HEAD_IS's units) this ear grows; facefx.cpp's ear_spot is the phone's."""
    broad = ear["box"][2] / max(1, ear["box"][3])
    out = (EAR_OUT_ROUND if broad > EAR_ROUND else EAR_OUT) * size
    lean = math.atan2(ear["spread"] * HEAD_TALL, SKULL[0][1] - HEAD_TOP[1] + ear["lift"] * HEAD_TALL) * out
    sink = ear["size"] * size * broad * HEAD_TALL * EAR_SINK * math.sin(lean) ** 2
    return ear["side"] * SKULL[1][0] * math.sin(lean), SKULL[0][1] - SKULL[1][1] * math.cos(lean) + sink, EAR_Z


def _ears(d, name: str, look: Look, t: float, size: float, extras: bool) -> None:
    """Ears grow from the top of the head, either side of its middle line, sized to the face (never measured from the
    eyes: user 2026-12-23 "bunny ears is not aligned properly"). They bounce a little and lag when you turn."""
    v = look.v
    swing = EAR_BOUNCE.get(name, 3.0)
    crown = _on_head(look, 0.6)
    right, up, tilt = _head_axes(look)
    ears = ARTWORK.info()["ears"].get(name, ())

    place = head_pose(look.mesh) if look.mesh is not None else None

    def root(ear):
        if place is not None:  # on the skull itself, which turns, tilts and bows with the face as one solid piece
            return place(ear_spot(ear, size))
        return crown + (right * ear["side"] * ear["spread"] * size * v["turn"] + up * ear["lift"]) * v["tall"]

    whole = 1.0  # ears stay whole: shorter when there's no room above the head (user 2026-12-23: "bunny ears is clipped")
    for ear in ears:
        reach = ear["size"] * v["tall"] * size * ear["pivot"][1] / max(1, ear["box"][3]) * 1.04
        whole = min(whole, max(0.2, (float(root(ear)[1]) - 4) / max(1.0, reach)))
    look.ear_lag += (max(-0.15, min(0.15, -look.roll_speed * 0.06)) - look.ear_lag) * 0.25
    for ear in ears:
        image = ARTWORK.image(ear["file"])
        if image is None:
            continue
        side = ear["side"]
        k = ear["size"] * v["tall"] * size * whole / max(1, ear["box"][3])
        angle = 0.0
        if extras:
            angle = side * swing * math.sin(t * 9.0 + side) + math.degrees(look.ear_lag) * 0.6
            if name == "fox" and (t % 3.2) < 0.25:  # a quick flick
                angle -= side * 14 * math.sin(math.pi * (t % 3.2) / 0.25)
        _image_at(d, f"cf:{ear['file']}", image, root(ear), ear["pivot"], k, tilt + angle, v["turn"])


def _prop(d, name: str, look: Look, size: float, info: dict) -> None:
    """A picture worn on the head. What's worn on the face (glasses, a mustache) is put on at the eyes and narrows as
    the face turns. A hat is put on from the top of the forehead and sized to the head's own width, so it sits flush on
    every head (user 2026-12-24: "does not sit flush to the head"), and as its middle is "deep" eye gaps behind the
    forehead it slides the other way when the face turns and rises when it bows."""
    prop = info["props"].get(name)
    if not prop:
        return
    v = look.v
    turn = math.cos(math.radians(max(-55.0, min(55.0, look.yaw)))) if look.mesh is not None else max(0.6, v["turn"])
    if "top" in prop:
        k = v["broad"] / prop["wide"]
        # it stands on the head, so it narrows as the head turns and shortens as it bows, as the head itself does
        across, tall = (max(0.72, min(1.0, x)) for x in look.shows)
        k *= (1 + (size - 1) * 0.5) * tall * SNUG.get(name, 1.0)
        _image_at(d, f"cf:{prop['file']}", ARTWORK.image(prop["file"]), _on_head(look, prop["deep"]),
                  prop["top"], k, _head_axes(look)[2], across / tall)
    elif "chin" in prop:  # what hangs from the chin, on the jaw's own line. Each half is as wide as that side of the
        # jaw looks now, so on a turned head the near side stays full and the far side narrows, as a real beard does
        image = ARTWORK.image(prop["file"])
        if image is None:
            return
        k = v["broad"] / prop["wide"] * (1 + (size - 1) * 0.5)
        half = max(1.0, prop["jaw"] * k / 2)
        if look.mesh is not None:
            left, right, chin = look.mesh[JAW[0], :2], look.mesh[JAW[1], :2], look.mesh[CHIN, :2]
        else:  # (the Preview's stand-in, facing the camera)
            chin = v["chin"]
            left, right = chin - _head_axes(look)[0] * half, chin + _head_axes(look)[0] * half
        across = right - left
        along = across / max(1.0, float(np.linalg.norm(across)))
        px, py = prop["chin"]
        d.save()
        d.translate(float(chin[0]), float(chin[1]))
        d.rotate(math.degrees(math.atan2(float(along[1]), float(along[0]))))
        for x0, wide, side in ((0.0, px, float((chin - left) @ along)), (px, image.width() - px, float((right - chin) @ along))):
            d.save()
            d.scale(k * max(0.3, min(1.0, side / half)), k)
            d.image(f"cf:{prop['file']}", image, x0 - px, -py, wide, image.height(), (x0, 0, wide, image.height()))
            d.restore()
        d.restore()
    else:
        pivot, k = prop["eyes"], v["gap"] / turn * size / prop["gap"]
        if name in SNUG:  # drawn smaller about the middle of the face, so its inner edge is under the paint's
            middle = (pivot[0], pivot[1] + prop["gap"] * 0.9)
            pivot = tuple(m + (p - m) / SNUG[name] for p, m in zip(pivot, middle))
            k *= SNUG[name]
        at = v["mid"]
        place = head_pose(look.mesh) if name == "lion" and look.mesh is not None else None
        if place is not None:  # a mane goes round the head, not the face: further back as the head turns
            at = at + place((0.0, -2.6, MANE_Z)) - place((0.0, -2.6, EYES_Z))
        _image_at(d, f"cf:{prop['file']}", ARTWORK.image(prop["file"]), at, pivot, k, math.degrees(v["roll"]), turn)
    if f"{name}-nose" in info["props"]:
        _prop(d, f"{name}-nose", look, size, info)


def behind_fruit(d, looks, now: float, background: str = "black") -> None:
    """What's behind the fruit, over the camera's own picture and drawn before any fruit: a plain colour (user
    2026-12-23: "layer a background maybe black or an option for green, blue"), which needs nobody cut out, or the
    streamer's own room with them taken out of it."""
    if not engine_can():
        return
    cameras: dict[str, tuple[float, dict]] = {}
    for look in looks:
        if look.mesh is not None and look.face.get("leaf"):
            source, fade = str(look.face.get("source")), look.fade(now)
            if fade > cameras.get(source, (0.0, {}))[0]:
                cameras[source] = (fade, look.face)
    for fade, face in cameras.values():
        colour = BACKGROUNDS.get(background)
        if colour is None:
            d.hide_person(face, fade)
            continue
        a, b, c, _ = (np.array((x * d.width, y * d.height)) for x, y in face["leaf"])
        if (b - a)[0] * (c - a)[1] - (b - a)[1] * (c - a)[0] < 0:  # a mirrored camera: its corners the other way round
            a, b, c = b, a, c + b - a
        d.save()
        d.opacity(fade)
        d.translate(float(a[0]), float(a[1]))
        d.rotate(math.degrees(math.atan2(*(b - a)[::-1])))
        d.fill((*colour, 255), 0, 0, float(np.linalg.norm(b - a)), float(np.linalg.norm(c - a)))
        d.restore()


def _fruit(d, name: str, look: Look, t: float, size: float, info: dict, preview: bool = False,
           clock: float = 0.0) -> None:
    """The fruit floats where the streamer was, turned as their head is (a picture for every few degrees, one at a
    time), with their own eyes, brows and mouth on it. The Preview has no camera: a stand-in's go on it."""
    fruit = info["fruit"].get(name)
    if not fruit or (not preview and (look.mesh is None or not engine_can())):
        return
    v, face = look.v, look.live or look.face
    bw, bh = fruit["box"]
    k = fruit["tall"] * v["tall"] * size / bh
    middle = (v["mid"] + v["mouth"]) / 2
    at = middle + v["up"] * v["tall"] * (0.17 + 0.03 * math.sin(t * 2.4))
    if leaf := face.get("leaf"):  # whole, on the camera's own picture
        top, bottom = (f(y for _, y in leaf) * d.height for f in (min, max))
        k = min(k, 0.9 * (bottom - top) / bh)
        half, room = bh * k / 2, bottom - top
        at[1] = min(max(float(at[1]), top + half - room * 0.05), bottom - half + room * 0.1)
    was, degrees, pivot = d.opacity(), math.degrees(v["roll"]), (bw / 2, bh / 2)

    # One picture at a time (the user, 2026-12-25: "a mirage effect with a shadow copy when i move around": two turns
    # faded into each other showed two fruit at once). The nearest turn and nod, held until the head is clearly
    # nearer the next, then a quick fade over it.
    nods = sorted(int(n) for n in fruit.get("nods", {}))
    bow = max(nods[0], min(nods[-1], look.bow - LEVEL)) if nods else 0.0
    held = look.fruit if look.fruit and look.fruit[0] == name else None
    nod = held[1] if held else 0
    side = [n for n in nods if n * bow > 0]
    if side and abs(bow) > abs(side[0]) * (0.4 if nod == side[0] else 0.6):
        nod = side[0]
    elif nod and (not side or nod != side[0] or abs(bow) < abs(nod) * 0.4):
        nod = 0
    # (a head bent forward shows its crown: the row is the one made with the fruit's top towards the camera. The rows
    # were the other way round until the user's "check each fruit", 2026-12-25: a nod brought the snowman's scarf up
    # over the mouth and a look up put the hat over the eyes)
    files = fruit["nods"][str(-nod)] if nod else fruit["turns"]
    turns = sorted(int(a) for a in files)
    most = TURN_MOST.get(name, 90)  # (a thin fruit seen from the side has no room for a face)
    yaw = max(turns[0], -most, min(turns[-1], most, look.yaw))
    near = min(turns, key=lambda a: abs(a - yaw))
    step = (turns[1] - turns[0]) if len(turns) > 1 else 1
    turn_held = held[2] if held and held[1] == nod and held[2] in turns else near
    if abs(yaw - turn_held) > step * 0.5 + 2:  # clearly past halfway to the next
        turn_held = near
    file = files[str(turn_held)]
    if held is None:
        look.fruit = (name, nod, turn_held, file, "", clock)
    elif held[3] != file:
        look.fruit = (name, nod, turn_held, file, held[3], clock)
    _, _, _, file, before, since = look.fruit
    along = min(1.0, max(0.0, (clock - since) / FRUIT_SWAP_S)) if before and FRUIT_SWAP_S > 0 else 1.0
    if along < 1.0:  # the one before stays whole under the new one coming in: never see-through, never two for long
        _image_at(d, f"cf:{before}", ARTWORK.image(before), at, pivot, k, degrees)
        d.opacity(was * along)
    _image_at(d, f"cf:{file}", ARTWORK.image(file), at, pivot, k, degrees)
    d.opacity(was)
    yaw, bow = float(turn_held), float(nod)  # the face sits where the picture shown has it
    # the face goes round the fruit with the turn and the nod, and sits on it the size the fruit has room for
    turn = math.radians(yaw)
    # (not as far as the surface goes: at the rim the face hung off a thin fruit, and a nod put the mouth on a scarf or
    # the brows on a stalk)
    # The face is as big as the fruit has room for, measured by the head as it is, not as it's turned in the picture
    # shown: a head turned further than a thin fruit turns has its eyes closer together, and going by the picture's
    # turn made the face half as big again and hung the eyes off the banana (the user's first real camera test,
    # 2026-12-27). And it stays between the fruit's own edges in this very picture ("rows", face_rows.py).
    real = math.radians(max(-60.0, min(60.0, look.yaw))) if look.mesh is not None else turn
    wide = fruit["fit"] * fruit["body"]
    x = fruit["face"][0] + math.sin(turn) * min(fruit["body"], bw) * 0.24
    if edges := fruit.get("rows", {}).get(file):
        left, right = edges
        wide = min(wide, (right - left) * 0.92)
        room = max(0.0, (right - left - wide) / 2)
        x = (left + right) / 2 + max(-room, min(room, x - (left + right) / 2))
    s = wide * k / (v["gap"] / max(0.5, math.cos(real)) * 1.75)
    if edges and not preview:
        # a turned face reaches further on its near side: its brows, eyes and lips stay on the fruit, not past its edge
        over = (look.mesh[list(ON_FRUIT), :2] - middle) @ v["right"]
        least, most = float(over.min()), float(over.max())
        rim = (right - left) * 0.13
        s = min(s, (right - left - 2 * rim) * k / max(1.0, most - least))
        x = max(left + rim - least * s / k, min(right - rim - most * s / k, x))
    dx = (x - pivot[0]) * k
    dy = (fruit["face"][1] + math.sin(math.radians(bow)) * fruit["body"] * 0.2 - pivot[1]) * k
    spot = at + v["right"] * dx - v["up"] * dy
    if preview:
        part = info["stand_in"]["parts"][name]
        _image_at(d, f"cf:{part['file']}", ARTWORK.image(part["file"]), spot, part["middle"],
                  s * W / info["stand_in"]["size"][0], degrees)
        return
    points = look.mesh * s
    points[:, :2] += spot - middle * s
    d.face_parts(face, points, tint=tuple(int(fruit["skin"][i:i + 2], 16) for i in (1, 3, 5)))


def _put(d, key: str, x: float, y: float, s: float, turn: float = 0.0, opacity: float = 1.0) -> None:
    """A sprite centred on (x, y), s wide, in the face's gap units."""
    if opacity <= 0.01 or s <= 0:
        return
    was = d.opacity()
    d.save()
    d.translate(x, y)
    if turn:
        d.rotate(turn)
    d.opacity(was * opacity)
    d.image(f"cf:x:{key}", sprite(key), -s / 2, -s / 2, s, s)
    d.restore()


LEAVES = ("#e8742c", "#d84a2a", "#f0b03a")


RAINBOW = ("#ff3b3b", "#ff9a2e", "#ffe23a", "#4fd85a", "#3aa8ff", "#9a5cf0")
POUR = 22  # rows in Rainbow Mouth's stream


def react(d, name: str, look: Look, t: float, now: float, show: bool = False, size: float = 1.0) -> None:
    """The filter's moving extras (user 2026-12-23), in eye-gap units about the eyes' middle. show: the Preview, where
    nobody moves: what a face would set off is shown going."""
    op = look.v.get("open", 0.0)
    talk = min(1.0, max(0.0, (op - 0.08) / 0.12))
    if name == "rainbow":  # an open mouth pours one out, from the mouth itself, wherever the head turns
        wide = 1.0 if show else look.pour
        if wide > 0.01:
            v = look.v
            x, y = (float((v["mouth"] - v["mid"]) @ v[axis]) / max(1.0, v["gap"] * size) for axis in ("right", "up"))
            for k in range(POUR):  # soft rows of the six colours, each over the end of the one above: one stream
                u = (k + (t * 7) % 1) / POUR
                if u > wide:  # it runs out of the mouth, and the mouth shuts behind its end
                    break
                fade = min(1.0, u * 9) * min(1.0, (1 - u) * 3.5) * min(1.0, wide * 2)
                _put(d, "rainbow", x + 0.07 * u * math.sin(u * 7 - t * 5), -y + 0.1 + u * 2.7,
                     (0.62 + 0.75 * u) / size, 0, fade)
            for k in range(10):  # sparkles riding it down
                u = (t * 0.9 + k / 10) % 1
                if 0.08 < u < wide:
                    _put(d, "glow:#ffffff", x + (0.5 + 0.6 * u) * math.sin(k * 2.4) * 0.5 / size, -y + 0.1 + u * 2.7,
                         (0.16 + 0.1 * (k % 3)) / size, 0, min(1.0, (1 - u) * 3) * 0.9)
        return
    if name == "sparks":  # raised brows throw sparks
        up = 1.0 if show else look.brow_up
        if up > 0.02:
            for side in (-1, 1):
                for k in range(7):
                    u = (t * 1.6 + k / 7) % 1
                    q = math.radians(-90 + side * (20 + k * 17 % 60))
                    _put(d, "glow:#ffd23a" if k % 2 else "star", side * 0.55 + math.cos(q) * u * 1.3,
                         -0.55 + math.sin(q) * u * 1.3, (0.5 if k % 2 else 0.4) * (1 - u * 0.5), u * 140, up * (1 - u))
        return
    if name == "blinks":  # every blink sends up hearts
        burst = 0.35 if show else now - look.blink_at
        if burst < 1.1:
            u = burst / 1.1
            for side in (-0.5, 0.5):
                for k in range(3):
                    _put(d, "heart", side + (k - 1) * (0.14 + 0.3 * u) + 0.08 * math.sin(u * 8 + k), -0.25 - u * (1.3 + 0.35 * k),
                         0.26 + 0.28 * u, (k - 1) * 12, 1 - u * u)
        return
    if name == "sloth" and talk:
        for i in range(3):
            u = (t * 0.8 + i / 3) % 1
            _put(d, "z", 1.0 + u * 0.8, -0.2 - u * 1.2, 0.3 + 0.3 * u, -12, talk * (1 - u * 0.6))
    elif name == "bunny" and talk:
        _put(d, "carrot", 0.42, 1.25, 0.75, 8 * math.sin(t * 18), talk)
    elif name in ("bear", "lion") and op > 0.18:
        wide = min(1.0, (op - 0.18) / 0.12)
        for side in (-1, 1):
            for a in (-25, 0, 25):
                r = 0.95 + 0.25 * wide
                rad = math.radians(a)
                _put(d, "roar", side * r * math.cos(rad), 1.15 + r * math.sin(rad) * 0.8, 0.45 * wide, a * side, wide)
    elif name == "fox":
        for i in range(7):
            q = math.tau * (i / 7 + t * 0.25)
            _put(d, f"leaf:{LEAVES[i % 3]}", math.cos(q) * 1.9, 0.5 + math.sin(q) * 0.9 + 0.4 * math.sin(q * 2 + i),
                 0.32, math.degrees(q * 2 + i), 0.35 + 0.65 * talk)
    elif name == "flowers":
        for i in range(8):
            u = (t / 5 + i / 8) % 1
            _put(d, f"petal:{('#ffb11f', '#ffd23a')[i % 2]}", -2 + i * 0.55 + 0.25 * math.sin(u * 9 + i),
                 -2.2 + u * 4.5, 0.22, math.degrees(u * 9 + i), min(1.0, (1 - u) * 3))
        q = t * 1.3
        flap = abs(math.sin(t * 14))
        d.save()
        d.translate(math.cos(q) * 1.8, -1.4 - math.sin(q * 2) * 0.3)
        d.scale(0.35 + 0.65 * flap, 1.0)
        _put(d, "wing", 0, 0, 0.5)
        d.restore()
    elif name in ("glasses", "shades"):
        u = (t % 2.5) / 0.5
        if u < 1:
            for s in (-0.5, 0.5):
                _put(d, "glint", s - 0.25 + 0.5 * u, 0, 0.5 * math.sin(math.pi * u) + 0.05, 30, 0.9)
    elif name in ("hearts", "love") and talk:
        for i in range(5):
            u = (t * 0.7 + i / 5) % 1
            _put(d, "heart", (i - 2) * 0.35 + 0.2 * math.sin(u * 7 + i), 1.2 - u * 3, 0.25 + 0.3 * u, 0,
                 talk * (1 - u * 0.5))
    elif name in ("santa", "reindeer"):  # snow
        for i in range(14):
            u = (t / 6 + i * 0.618) % 1
            _put(d, "snow", -2.4 + (i * 0.37) % 4.8 + 0.2 * math.sin(u * 8 + i), -2.6 + u * 5.2, 0.1 + 0.05 * (i % 3), 0,
                 min(1.0, (1 - u) * 4))
    elif name == "horns":  # the tubes' light, breathing
        for s in (-1, 1):
            for y in (-1.1, -1.65, -2.2):
                _put(d, "glow:#ff3d9a", s * 1.38, y, 1.3, 0, 0.32 + 0.12 * math.sin(t * 3.0))
    elif name == "crown":
        for i in range(5):  # a sparkle on one point after another
            u = (t * 0.9 - i * 0.4) % 2.0
            if u < 0.5:
                _put(d, "star", (i - 2) * 0.62, -1.7 - 0.2 * (2 - abs(i - 2)), 0.42 * math.sin(math.pi * u / 0.5), u * 90)
    elif name == "witch":  # a green brew bubbling up
        for i in range(8):
            u = (t / 3.5 + i / 8) % 1
            _put(d, "glow:#9dff5a", -1.7 + i * 0.48 + 0.15 * math.sin(u * 9 + i), 1.6 - u * 3.4, 0.2 + 0.1 * (i % 3), 0,
                 math.sin(math.pi * u))
    elif name == "skull":
        for i in range(8):
            u = (t / 5 + i / 8) % 1
            _put(d, f"petal:{('#ff9a2e', '#ffc43a')[i % 2]}", -2 + i * 0.55 + 0.25 * math.sin(u * 9 + i),
                 -2.2 + u * 4.5, 0.2, math.degrees(u * 9 + i), min(1.0, (1 - u) * 3))
    elif name == "butterfly":
        for i in range(3):
            q = t * 1.1 + i * math.tau / 3
            d.save()
            d.translate(math.cos(q) * 1.9, -0.5 - math.sin(q * 2 + i) * 0.7)
            d.scale(0.3 + 0.7 * abs(math.sin(t * 12 + i)), 1.0)
            _put(d, "wing:#8a5cf0", 0, 0, 0.42)
            d.restore()
    elif name == "mushroom":
        for i in range(10):
            u = (t / 4 + i / 10) % 1
            _put(d, "glow:#fff0aa", -1.6 + i * 0.36 + 0.2 * math.sin(u * 8 + i), -1.3 - u * 2.2,
                 0.22 * (1 + math.sin(math.pi * u)), 0, math.sin(math.pi * u))
    elif name == "mask":
        for i in range(7):
            q = math.tau * (t / 5 + i / 7)
            _put(d, "glow:#dcff6e", math.cos(q) * 1.8, -math.sin(q) * 0.9 - 0.4 * math.sin(q * 3 + i), 0.24, 0,
                 0.6 + 0.4 * math.sin(t * 5 + i))
    elif name == "sparkle":
        burst = now - look.blink_at
        if burst < 0.45:
            u = burst / 0.45
            for i in range(10):
                q = math.tau * i / 10
                r = 1 + u * 0.8
                _put(d, "star", math.cos(q) * r, -0.1 + math.sin(q) * r * 0.8, 0.34 * (1 - u * 0.4), 0, 1 - u * 0.7)


# Who picked what -------------------------------------------------------------------------------------------------

_LOCK = threading.Lock()
PICK: dict[str, Any] = {}  # a viewer's pick on now: {"name", "by", "until", "bits": it was picked with Bits}
WAITING: list[tuple[str, str, bool]] = []  # (filter, who, paid): picks that came during one made with Bits, on after it
# (user 2026-12-30 "make all things that might benefit from gifts be integrated with tiktok", optional) a Filter Rewards
# row can name a TikTok gift too, heard through TikFinity: its app runs only on Windows, so only there is it offered
GIFTS_ON = sys.platform == "win32"
GIFTS_WAITING = 5  # gifts kept waiting their turn behind a paid pick, at most
_SETTINGS: dict[str, Any] = {}
_CHAT = {"version": -1, "seen": None, "last": float("-inf")}
REWARD = community.OwnReward("Critter Face", 300, "Type a filter: sloth, bunny, bear, fox, banana... (or anything for a surprise)",
                             ask_text=True)
KICK_REWARD = community.KickReward("Critter Face", 300, REWARD.prompt, key=f"{KIND}:kick", ask_text=True)
KICK_FILTER_REWARDS: dict[str, community.KickReward] = {}  # as FILTER_REWARDS, on Kick (user 2026-12-30)
FILTER_REWARDS: dict[str, community.OwnReward] = {}  # (user 2026-12-28) a reward of its own for a filter: one a row


def _rows(settings: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Filter Rewards lines as (filter, Twitch reward id, TikTok gift, Kick reward id): "sloth | <id> | rose | <id>"
    (the last two are optional)."""
    out = []
    for line in str(settings.get("filter_rewards") or "").splitlines():
        parts = [part.strip() for part in line.split("|")] + ["", "", ""]
        if parts[0] in NAMES:
            out.append((parts[0], parts[1], parts[2], parts[3]))
    return out


def reward_rows(settings: dict[str, Any]) -> list[tuple[str, str]]:
    """Filter Rewards as (filter, the reward's id): one a line, "sloth | <id>". A row with no reward isn't one (a row
    with only a TikTok gift: "sloth |  | rose")."""
    return [(name, reward) for name, reward, _gift, _kick in _rows(settings) if reward]


def gift_rows(settings: dict[str, Any]) -> list[tuple[str, str]]:
    """Filter Rewards with a TikTok gift as (filter, the gift's name in small letters)."""
    return [(name, gift.lower()) for name, _reward, gift, _kick in _rows(settings) if gift]


def kick_rows(settings: dict[str, Any]) -> list[tuple[str, str]]:
    """Filter Rewards with a Kick reward as (filter, the reward's id)."""
    return [(name, kick) for name, _reward, _gift, kick in _rows(settings) if kick]


def gift_choices() -> list[tuple]:
    """The TikTok Gift column's list: None, then every gift TikFinity knows or was seen, by its coins, each with its
    name alone for the closed box when the whole label won't fit (a price never cut in half)."""
    from sprigcast.chat import tikfinity
    from sprigcast.core.lang import tr

    out = [("", tr("None"))]
    for gift, coins in tikfinity.gift_choices():
        out.append((gift.lower(), tr("{gift} ({coins} coins)", gift=gift, coins=f"{coins:,}") if coins > 1
                    else tr("{gift} (1 coin)", gift=gift) if coins else gift, gift))
    return out


def hold_rewards(settings: dict[str, Any]) -> None:
    """The picked rewards, held (once a second): the one a viewer types a filter with, and each filter's own."""
    REWARD.ensure(picked=settings.get("reward_id"))
    KICK_REWARD.ensure(picked=settings.get("kick_reward_id"))
    _hold(reward_rows(settings), FILTER_REWARDS, lambda name, key: community.OwnReward(NAMES[name], 300, "", key=key))
    _hold(kick_rows(settings), KICK_FILTER_REWARDS,
          lambda name, key: community.KickReward(NAMES[name], 300, "", key=f"{key}:kick"))


def _hold(rows: list[tuple[str, str]], held_as: dict, make) -> None:
    wanted: dict[str, tuple[str, str]] = {}
    for name, picked in rows:
        nth = sum(1 for held, _picked in wanted.values() if held == name)
        wanted[name if not nth else f"{name}:{nth + 1}"] = (name, picked)  # a filter can have more than one
    for key in [key for key in held_as if key not in wanted]:
        gone = held_as.pop(key)
        gone.ensure(picked="")
        if gone in community._REWARDS:
            community._REWARDS.remove(gone)
    for key, (name, picked) in wanted.items():
        if key not in held_as:
            held_as[key] = make(name, f"{KIND}:{key}")
        held_as[key].ensure(picked=picked)


def filter_named(text: str) -> str | None:
    """A filter from what a viewer typed ("sloth", "Sloth Face", "heart eyes"...); None when nothing fits."""
    words = " ".join(str(text or "").lower().replace("!face", " ").split())
    if not words:
        return None
    first = words.split()[0]
    for fits in (lambda key, name: words in (key, name), lambda key, name: first == key,
                 lambda key, name: first == name.split()[0], lambda key, name: first in name.split()):  # "mustache"
        for key, label in FILTERS:
            if fits(key, label.lower()):
                return key
    return None


def wear(name: str, by: str = "", seconds: float | None = None, now: float | None = None, bits: bool = False) -> None:
    """A filter goes on for a while (a viewer's pick), then the streamer's own comes back."""
    now = time.monotonic() if now is None else now
    seconds = _n(_SETTINGS, "pick_s", 30, 5, 600) if seconds is None else seconds
    with _LOCK:
        PICK.update(name=name, by=str(by)[:40], until=now + seconds, bits=bits)


def _pick(now: float) -> dict[str, Any]:
    """The viewer's pick on now ({} for none); one that waited for a pick made with Bits goes on once that ends."""
    with _LOCK:
        if not PICK or now >= PICK["until"]:
            PICK.clear()
            if WAITING:
                name, by, paid = WAITING.pop(0)
                PICK.update(name=name, by=by[:40], until=now + _n(_SETTINGS, "pick_s", 30, 5, 600), bits=paid)
        return dict(PICK)


def on_now(settings: dict[str, Any], now: float | None = None) -> str:
    """The filter showing: a viewer's pick while it lasts, else the streamer's own ("" for none)."""
    now = time.monotonic() if now is None else now
    if pick := _pick(now):
        return pick["name"]
    name = str(settings.get("filter") or "")
    return name if name in NAMES else ""


def beauty_of(settings: dict[str, Any]) -> tuple[str, float]:
    """The beauty look on ("" for none) and how strong, 0 to 1."""
    beauty = str(settings.get("beauty") or "")
    return (beauty if beauty in TOUCH else ""), _n(settings, "beauty_amount", 70, 0, 100) / 100


def _say(text: str, place: str = "twitch") -> None:
    if _SETTINGS.get("say_chat", True):
        community.say_on(place, text)


def from_chat(message, now: float) -> str:
    """!face [name]: what to say back ("" for nothing)."""
    from sprigcast import chat_bot, viewer_requests

    settings = dict(_SETTINGS)
    words = message.text.strip()[5:].strip()
    if not words:
        return "Critter Faces: " + ", ".join(label for _, label in FILTERS) + "."
    is_mod = bool(MODS & set(message.badges))
    if words.lower() == "off":
        if is_mod:
            with _LOCK:
                PICK.clear()
                WAITING.clear()
        return ""
    if not settings.get("chat_pick", True):
        return ""
    name = filter_named(words)
    if name is None:
        return f"@{message.user} there's no {words[:30]} filter. Type !face for the list."
    wait = _n(settings, "wait_s", 10, 0, 600)
    if not is_mod and now - _CHAT["last"] < wait:
        return ""
    if not is_mod and (pick := _pick(now)).get("bits"):  # (nothing is charged)
        return f"@{message.user} {NAMES[pick['name']]} is on for {math.ceil(pick['until'] - now)} more seconds."
    if not is_mod:
        why = viewer_requests.charge(chat_bot.viewer_key(message), int(_n(settings, "cost", 200, 0, 10_000_000)))
        if why:
            return f"@{message.user} {why}"
    _CHAT["last"] = now
    wear(name, message.user, now=now)
    return f"{message.user} gave the streamer {NAMES[name]}!"


def read_chat(api, now: float) -> None:
    """!face in chat, on the UI thread once a second (only while Critter Faces is added)."""
    old = (getattr(getattr(api, "col", None), "retired", None) or {}).get(KIND)  # (a garden from before it was a tool)
    if old and (leaf := json.dumps(old, sort_keys=True, default=str)) not in _ASKED:  # once for each old leaf: the
        _ASKED.add(leaf)  # garden keeps it, and asking every second filled the log (Dew, 0.7 test build 7)
        adopt(old)
    s = in_use(settings())
    _SETTINGS.clear()
    _SETTINGS.update(s)
    put_on(cameras_of(getattr(api, "col", None)) if api is not None else None)
    hold_rewards(s)
    ARTWORK.tidy()  # (here too: with the filter off nothing draws, and the last one's pictures stayed)
    version = FEED.version
    if version == _CHAT["version"]:
        return
    _CHAT["version"], lines = FEED.snapshot()
    if _CHAT["seen"] is None:  # what chat said before it was added isn't for it
        _CHAT["seen"] = max((line.at for line in lines), default=0.0)
        return
    newest = _CHAT["seen"]
    for line in lines:
        if line.at <= _CHAT["seen"]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") or not message.text.lower().startswith("!face"):
            continue
        if (reply := from_chat(message, now)):
            _say(reply, message.platform)
    _CHAT["seen"] = newest


def heard(event) -> str | None:
    """A redemption of a picked reward: a filter's own puts that one on (one of them, when a reward has several), and
    the other one's text picks the filter (or a surprise)."""
    settings = dict(_SETTINGS)
    if settings and event.platform == "tiktok" and event.kind == "cheer" and GIFTS_ON:
        return gift(event, settings)
    if not settings or event.kind != "redeem" or event.platform not in ("twitch", "kick") or not event.reward_id:
        return None
    typed, rows = (KICK_REWARD, KICK_FILTER_REWARDS) if event.platform == "kick" else (REWARD, FILTER_REWARDS)
    own = [(key.partition(":")[0], held) for key, held in list(rows.items()) if held.id == event.reward_id]
    if not own and event.reward_id != typed.id:
        return None
    name, reward = random.choice(own) if own else ("", typed)
    if why := community.gated(event, KIND, reward):
        return why
    name = name or filter_named(event.text) or random.choice([k for k, _ in FILTERS])
    reward.settle(event.ref, True)
    if _pick(time.monotonic()).get("bits"):
        with _LOCK:
            WAITING.append((name, str(event.user), False))
    else:
        wear(name, event.user)
    _say(f"{event.user} gave the streamer {NAMES[name]}!", event.platform)
    return name


def gift(event, settings: dict[str, Any], now: float | None = None) -> str | None:
    """A TikTok gift a Filter Rewards row names puts that filter on (the first, when several name it), as a paid
    pick: nothing cuts it short, and one sent while another paid pick is on waits its turn (GIFTS_WAITING at most).
    A streak ("Rose ×10") is one pick. None: no row names that gift."""
    from sprigcast.chat import tikfinity

    sent = tikfinity.gift_key(getattr(event, "reward", ""))
    names = [name for name, wanted in gift_rows(settings) if tikfinity.gift_key(wanted) == sent]
    if not sent or not names:
        return None
    if community.ignored_event(event):
        return "ignored"
    if (ref := str(getattr(event, "id", "") or "")) and ref in _GIFTS_SEEN:
        return "seen"
    if ref:
        if len(_GIFTS_SEEN) > 2000:  # a long stream: forget the oldest ones' ids
            _GIFTS_SEEN.clear()
        _GIFTS_SEEN.add(ref)
    now = time.monotonic() if now is None else now
    name, by = names[0], str(event.user or "")  # (Peony: a paid gift is never left to chance) the first row wins
    paid_on = bool(_pick(now).get("bits"))  # (Marigold) a paid pick run out lets the next one waiting on first
    with _LOCK:
        if paid_on:
            paid = [(n, b[:40]) for n, b, p in WAITING if p]  # (redemptions waiting don't crowd a gift out)
            if len(paid) >= GIFTS_WAITING or (name, by[:40]) in paid:
                log.info("critter faces: a gift's %s wasn't kept (%d paid picks waiting)", name, len(paid))
                _tiktok_say(settings, f"{by}, thanks for the {sent_name(event)}! Too many filters are waiting, so "
                                      f"{NAMES[name]} couldn't go on.")
                return "full"
            WAITING.append((name, by, True))
    if not paid_on:
        wear(name, by, now=now, bits=True)
    _tiktok_say(settings, f"{by} gave the streamer {NAMES[name]}!")
    return name


def sent_name(event) -> str:
    """The gift's own name, without a streak's "×10"."""
    return str(getattr(event, "reward", "") or "").rsplit(" ×", 1)[0].strip() or "gift"


def _tiktok_say(settings: dict[str, Any], text: str) -> None:
    if not settings.get("say_chat", True):
        return
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, ("tiktok",))
    except Exception:  # noqa: BLE001 - a line that can't go is only a line
        log.debug("critter faces: a TikTok line couldn't go", exc_info=True)


_GIFTS_SEEN: set[str] = set()


def _heard(event) -> None:
    try:
        heard(event)
    except Exception:
        log.debug("critter faces: a redemption couldn't be read", exc_info=True)


EVENTS.listen(_heard)


def _look(api) -> None:
    try:
        read_chat(api, time.monotonic())
    except Exception:
        log.debug("critter faces: chat couldn't be read", exc_info=True)


_TIMER = community.every(1000, _look)


# The Twitch extension's Face & Voice page ---------------------------------------------------------------------------
# (user 2026-12-29, the free and Bits split) a viewer picks a filter there: free, or for the Bits the streamer set.

PRICES = (("0", "Free"), ("25", "25 Bits"), ("50", "50 Bits"), ("100", "100 Bits"), ("250", "250 Bits"),
          ("500", "500 Bits"), ("off", "Not Offered"))  # the extension's boost-<n> products
FREE = {"glasses", "shades", "hearts", "stache", "crown", "love", "sparkle", *SHAPES, *REACTIONS}
SHOWN_S = 3.0  # a camera drawn this lately is on the stream or in the preview


def usual_price(name: str) -> int:
    """A filter's Bits (0: free) until the streamer sets its own."""
    if name in FREE:
        return 0
    return 100 if name in FRUIT or name in dict(dict(GALLERY)["Critters"]) else 50


def extension_prices(settings: dict[str, Any]) -> dict[str, int]:
    """{filter: Bits, 0 for free}: what the page offers, only what this computer's engine can draw."""
    own = {}
    for line in str(settings.get("extension_prices") or "").splitlines():
        name, _bar, price = (part.strip() for part in line.partition("|"))
        if name in NAMES and price in dict(PRICES):
            own[name] = price
    out = {}
    for name in NAMES:
        price = own.get(name, str(usual_price(name)))
        can = warp_can() if name in SHAPES else engine_can() if kind_of(name) in ("paint", "fruit") else True
        if price != "off" and can:
            out[name] = int(price)
    return out


def _why_not(now: float) -> str:
    """Why no pick from the extension can go on now ("" when one can)."""
    if not _SETTINGS.get("extension", False):
        return "Face filters aren't on right now."
    if now - SEEN["at"] > SHOWN_S:
        return "The streamer's camera isn't showing right now."
    if pick := _pick(now):
        return f"{NAMES[pick['name']]} is on for {math.ceil(pick['until'] - now)} more seconds."
    return ""


def extension_view(settings: dict[str, Any]) -> dict[str, Any] | None:
    """The page's filters: {"faces": [[id, name, group, Bits (0: free)]], "on": [id, who, when it ends] or None (a
    viewer's pick), "wait": seconds until a free pick can go on, "shown": the camera is}. None: the streamer hasn't
    turned it on."""
    settings = in_use(settings)
    if not settings.get("extension", False):
        return None
    now, prices = time.monotonic(), extension_prices(settings)
    pick = _pick(now)
    left = pick["until"] - now if pick else 0.0
    wait = max(left, _CHAT["last"] + _n(settings, "wait_s", 10, 0, 600) - now, 0.0)
    return {"faces": [[key, label, title, prices[key]] for title, pairs in GALLERY for key, label in pairs if key in prices],
            "on": [pick["name"], pick["by"], round(time.time() + left)] if pick else None,
            "wait": math.ceil(wait), "shown": now - SEEN["at"] <= SHOWN_S}


def extension_pick(key: str, name: str, face: str) -> tuple[bool, str]:
    """A viewer's free pick: (it went on, words for them). One at a time, with !face's wait between two."""
    now = time.monotonic()
    if why := _why_not(now):
        return False, why
    if extension_prices(_SETTINGS).get(face) != 0:
        return False, "That filter isn't free right now."
    if (left := _CHAT["last"] + _n(_SETTINGS, "wait_s", 10, 0, 600) - now) > 0:
        return False, f"Try again in {math.ceil(left)} seconds."
    _CHAT["last"] = now
    return _put_on_by(name, face, now, False)


def extension_boosts(settings: dict[str, Any]) -> list[list]:
    """The filters for Bits: [[id, label, Bits]]."""
    settings = in_use(settings)
    if not settings.get("extension", False):
        return []
    return [[face, NAMES[face], bits] for face, bits in extension_prices(settings).items() if bits]


def extension_boost(key: str, name: str, boost: str) -> tuple[bool, str]:
    """A pick made with Bits: (it went on, words for the viewer). One that can't now is kept for them by the extension,
    and is good later whatever the filter costs by then."""
    now = time.monotonic()
    if boost not in NAMES:
        return False, "That filter isn't there any more."
    if why := _why_not(now):
        return False, why
    if boost not in extension_prices(_SETTINGS):
        return False, "The streamer isn't offering that filter right now."
    return _put_on_by(name, boost, now, True)


def _put_on_by(viewer: str, face: str, now: float, bits: bool) -> tuple[bool, str]:
    wear(face, viewer, now=now, bits=bits)
    _say(f"{viewer} gave the streamer {NAMES[face]}!")
    return True, f"{NAMES[face]} is on!"


# The leaf --------------------------------------------------------------------------------------------------------

# The part of the Preview's canvas (x, y, wide, high) a gallery picture shows: the face close up, or with room for what's
# on the head.
CLOSE, ROOMY, TALL, WHOLE = (658, 234, 620, 490), (523, 85, 890, 703), (448, 0, 1040, 822), (340, 40, 1240, 980)
TILE = {**dict.fromkeys((*TOUCH, "skull", "butterfly", "love", "shades", "glasses", "hearts", "stache", "mask"), CLOSE),
        **dict.fromkeys(("bunny", "santa", "witch", "reindeer", "mushroom", "horns", "crown", "lion", "wigpink", "wigcurly",
                         "astronaut"), TALL),
        **dict.fromkeys(FRUIT, WHOLE)}
SEEN = {"at": float("-inf")}  # when a Critter Faces leaf was last drawn: the gallery's Preview shows the camera then


def tile(key: str, detail: float = 0.35):
    """A gallery picture: the stand-in wearing one filter or beauty look (a QImage)."""
    beauty = key if key in TOUCH else ""
    image = CritterFacesSource.sample({"filter": "" if beauty else key, "beauty": beauty}, detail)
    k = image.width() / W
    return image.copy(*(round(v * k) for v in TILE.get(key, ROOMY)))


def _stand_in(d, name: str, beauty: str = "", amount: float = 1.0) -> Look:
    """The Preview's person (made up: tools/critter_art/models/face_person.py), as a camera would show them, with the
    beauty look and the filter's face paint on. The fruit takes their place."""
    info = ARTWORK.info().get("stand_in")
    if info is None:  # their pictures are still on their way (sprigcast/art_packs.py): nobody yet
        return Look()
    k = W / info["size"][0]
    top = H - info["size"][1] * k

    def picture(key: str, opacity: float = 1.0) -> None:
        part = info["wearing"].get(key, {}) if key else {"file": info["file"], "at": (0, 0)}
        image = ARTWORK.image(part["file"]) if part else None
        if image is not None and opacity > 0:
            was = d.opacity()
            d.opacity(was * opacity)
            d.image(f"cf:{part['file']}", image, part["at"][0] * k, top + part["at"][1] * k, image.width() * k, image.height() * k)
            d.opacity(was)

    def spot(p):
        return (p[0] * k / W, (top + p[1] * k) / H)

    if kind_of(name) != "fruit":
        picture("")
        if beauty in TOUCH:
            picture("soft" if beauty == "soft" else "fresh", amount)
            picture(beauty if beauty in MAKEUP else "none", amount)
        picture(name or "none")
    look = Look()
    look.follow({"eyes": tuple(spot(p) for p in info["eyes"]), "top": spot(info["top"]), "chin": spot(info["chin"]),
                 "mouth": spot(info["mouth"]), "mouth_open": 0.2, "skin": info["skin"]}, 0.0, W, H)
    look.started = -1.0
    look.bow = LEVEL  # a level head: the fruit isn't nodding
    return look


class CritterFaces:
    """The tool (user 2026-12-27: "do not add it as a sprig, if installed it goes into tools, plugin and then we adjust
    the settings there", "and link it to the webcam from there"): its settings, kept with the plugin, on its Tools >
    Plugins page (app/plugins_window.py's "Tool" plugins). It has no leaf: the filter is drawn on the camera's own
    picture (core/worn.py), so it stays in the camera's frame, under whatever is over the camera, on every canvas."""

    kind = KIND
    label = "Critter Faces"
    on_key = "on"  # the switch on its card and in its pop-up's head (Petal 01-02: every plugin has one)
    unshown = ("on",)
    defaults = {"on": True, "cameras": [], "filter": "sloth", "beauty": "", "beauty_amount": 70, "background": "black", "chat_pick": True, "cost": 200, "reward_id": "", "kick_reward_id": "", "filter_rewards": "", "pick_s": 30,
                "wait_s": 10, "size": 100, "extras": True, "say_chat": True, "guest": "", "extension": False, "extension_prices": ""}
    ranges = {"cost": (0, 10_000_000, 50, ""), "pick_s": (5, 600, 5, "s"), "wait_s": (0, 600, 1, "s"),
              "beauty_amount": (0, 100, 5, "%"), "size": (60, 160, 5, "%")}
    choices = {"filter": (("", "None"),) + FILTERS, "beauty": (("", "None"),) + BEAUTY,
               "guest": (("", "Same As Mine"),) + tuple(pair for pair in FILTERS if pair[0] not in FRUIT),
               "background": (("black", "Black"), ("green", "Green"), ("blue", "Blue"), ("room", "My Room"))}
    labels = {"cameras": "Cameras", "filter": "Filter", "beauty": "Beauty", "beauty_amount": "Beauty Strength", "background": "Behind the Fruit", "chat_pick": "Chat Can Pick (!face)",
              "cost": "Each Pick Costs", "reward_id": "Twitch Reward to Type a Filter", "kick_reward_id": "Kick Reward to Type a Filter", "filter_rewards": "Filter Rewards", "pick_s": "A Pick Lasts", "wait_s": "Wait Between Picks", "size": "Size",
              "extras": "Moving Extras", "say_chat": "Say Each Pick in Chat", "guest": "A Guest's Filter",
              "extension": "Viewers Can Pick", "extension_prices": "Change a Price"}
    cards = (("Filter", ("cameras", "filter", "guest", "beauty", "beauty_amount", "background", "size", "extras")),
             ("Viewers", ("chat_pick", "cost", "reward_id", "kick_reward_id", "filter_rewards", "pick_s", "wait_s", "say_chat")),
             ("Twitch Extension", ("extension", "extension_prices")))
    steps = (("Your Filter", ("cameras", "filter", "guest", "beauty", "beauty_amount", "background", "size", "extras")),
             ("Viewers Pick", ("chat_pick", "cost", "reward_id", "kick_reward_id", "filter_rewards", "pick_s", "wait_s", "say_chat")),
             ("Twitch Extension", ("extension", "extension_prices")))
    hints = {"beauty": "Works on your camera before its own Color filters, so a strong color look won't quite match."}
    step_platforms = {}
    camera_keys = {"cameras"}  # none picked: any camera (app/cameras_pick.py)
    tables = {"filter_rewards": (("Filter", "choice", FILTERS), ("Twitch Reward", "reward", ("twitch", "")),
                                 ("Kick Reward", "reward", ("kick", ""), 3),
                                 *((("TikTok Gift", "choice", gift_choices, 2),) if GIFTS_ON else ())),
              "extension_prices": (("Filter", "choice", FILTERS), ("Price", "choice", PRICES))}
    page_buttons = (("Filter Gallery", "open_gallery"),)
    reward_picks = {"reward_id": ("twitch", lambda: REWARD), "kick_reward_id": ("kick", lambda: KICK_REWARD)}  # picked from Tools → Rewards

    @classmethod
    def load_settings(cls) -> dict[str, Any]:
        return settings()

    @classmethod
    def save_settings(cls, values: dict[str, Any]) -> None:
        save(values)

    @classmethod
    def open_gallery(cls, window) -> None:
        _open_gallery(window)

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        s = {**cls.defaults, **settings}
        name = str(s.get("filter") or "")
        beauty, amount = beauty_of(s)
        if simulation == "twitch:redeem":
            name = "apple"
        image, p = painted.canvas(W, H, detail)
        try:
            d = drawn.Drawn(W, H)
            name = name if name in NAMES else ""
            if name in FRUIT and (colour := BACKGROUNDS.get(str(s.get("background")))):
                d.fill((*colour, 255), 0, 0, W, H)
            look = _stand_in(d, name, beauty, amount)
            draw_filter(d, name, look, 0.05, _n(s, "size", 100, 60, 160) / 100,
                        bool(s.get("extras", True)), True, beauty, amount)
            from PySide6.QtCore import QRectF

            p.drawImage(QRectF(0, 0, W, H), d.paint())
        finally:
            p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:redeem", "A Viewer Picks Apple", "twitch"), ("chat:face", "!face bunny In Chat", "")]

    @classmethod
    def simulate(cls, simulation: str) -> bool:
        if simulation == "twitch:redeem":
            wear("apple", "Moplet", 10)
            return True
        if simulation == "chat:face":
            wear("bunny", "Fern", 10)
            return True
        return False


TOOL = CritterFaces
CritterFacesSource = CritterFaces  # (its name while it was a leaf, to 0.7 test build 5)


# Its settings, kept with the plugin ----------------------------------------------------------------------------------

FILE = "critter-faces.json"
_SAVED: dict[str, Any] = {}  # as read: {"at": the file's time, "values": {...}}


def _file() -> Path | None:
    return community.data_file(FILE)


def settings() -> dict[str, Any]:
    """The tool's settings with its defaults. Read again when the file changes; none saved yet: what a Critter Faces
    leaf in the garden had (0.7 test builds to 5), so a garden made then carries on with the same filter."""
    path = _file()
    try:
        at = path.stat().st_mtime_ns if path is not None else None
    except OSError:
        at = None
    if _SAVED.get("at", ...) != at or "values" not in _SAVED:
        values: dict[str, Any] = {}
        if at is not None:
            try:
                read = json.loads(path.read_text("utf-8"))
                values = read if isinstance(read, dict) else {}
            except (OSError, ValueError):
                log.warning("critter faces: its settings couldn't be read, so it starts from the usual ones")
        if "cameras" not in values and "camera" in values:  # one camera or any, before several could be picked (to v77)
            values["cameras"] = [str(values["camera"])] if values["camera"] else []
        _SAVED.update(at=at, values=values)
    return {**CritterFaces.defaults, **_SAVED["values"]}


def in_use(s: dict[str, Any]) -> dict[str, Any]:
    """These settings as they count now: switched off, nothing is worn, and chat and the extension can't pick."""
    if s.get("on", True):
        return s
    return {**s, "filter": "", "beauty": "", "chat_pick": False, "extension": False, "reward_id": "",
            "kick_reward_id": "", "filter_rewards": ""}


FROM_LEAF = "from_leaf"  # in the saved file only: "nothing on" while all it holds is an old leaf's empty choice


def save(values: dict[str, Any], **notes: str) -> None:
    """Keep these settings (only the tool's own keys), and put them on the camera now."""
    was = settings()["on"]
    kept = {k: values[k] for k in CritterFaces.defaults if k in values}
    kept.update({k: v for k, v in notes.items() if v})
    path = _file()
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            aside = path.with_suffix(".json.new")
            aside.write_text(json.dumps(kept, indent=1), "utf-8")
            aside.replace(path)
        except OSError:
            log.warning("critter faces: its settings couldn't be saved", exc_info=True)
    if was != kept.get("on", True):
        log.info("critter faces: switched %s", "on" if kept.get("on", True) else "off, no camera wears it")
    _SAVED.pop("at", None)
    _SAVED["values"] = kept
    _SETTINGS.clear()
    _SETTINGS.update(in_use({**CritterFaces.defaults, **kept}))
    put_on()


def change(key: str, value: Any) -> None:
    """One setting changed (the Gallery's taps)."""
    now = settings()
    if key in ("filter", "beauty") and value and not now["on"]:  # a filter picked while it's off turns it on
        save({**now, key: value, "on": True})
    elif now.get(key) != value:
        save({**now, key: value})


_ASKED: set[str] = set()  # the old leaves adopt() has answered for since SprigCast started


def adopt(old: dict[str, Any] | None) -> bool:
    """What a Critter Faces leaf had, from a garden made before it was a tool: taken when nothing is saved yet. A
    first garden whose leaf had nothing on gives way to the next garden's that had (Dew, 0.7 test build 6: Main opened
    first with no filter, so Test Garden's Sloth Face was lost), until the streamer changes a setting themselves."""
    path = _file()
    if not old or path is None:
        return False
    worn_there = NAMES.get(str(old.get("filter") or "")) or dict(BEAUTY).get(str(old.get("beauty") or ""))
    if path.exists():
        if not (worn_there and settings().get(FROM_LEAF) == "nothing on"):
            if worn_there:
                log.info("critter faces: a garden's old leaf had %s; the tool keeps what is set in Tools > Plugins", worn_there)
            return False
    save({**CritterFaces.defaults, **{k: v for k, v in old.items() if k in CritterFaces.defaults}},
         **{FROM_LEAF: "" if worn_there else "nothing on"})
    log.info("critter faces: carried on from the garden's old leaf (%s)", worn_there or "no filter")
    return True


# On the camera ---------------------------------------------------------------------------------------------------------

class Wearer:
    """The filter on one camera: draw() is the engine's call for each of the camera's pictures (core/worn.py)."""

    def __init__(self, camera: str):
        self.camera = camera
        self.looks: dict[Any, Look] = {}
        self.found_at = float("-inf")  # when a face was last in the picture
        self.drawn_at = float("-inf")  # when the camera was last drawn with something on
        self.looking_since = float("inf")  # since when a face is looked for and none found
        self.status = "no filter on"
        self.dim = 1.0  # how bright what's drawn is, for the room it's in
        self.face: dict | None = None  # the streamer's face as last followed, for the Gallery's close-up
        self._said: tuple = ("", False)  # what the log last heard: (what's on, a face followed)
        self._said_at = float("-inf")
        self._failed = False

    def _say(self, now: float, label: str, found: bool) -> None:
        """One log line when what it's doing changes (Dew, build 5: "logs can't tell whether it worked"): a filter put
        on or taken off, a face found, the face gone. At most one every SAY_S, so someone walking in and out of the
        picture doesn't fill the log; a change that lasts is said once the wait is over."""
        state = (label, found)
        if state == self._said or now - self._said_at < SAY_S:
            return
        if not label:
            log.info("critter faces: no filter on (camera %s)", self.camera)
        elif found:
            log.info("critter faces: %s on a face (camera %s, %d followed%s)", label, self.camera, len(self.looks),
                     f", drawn {self.dim * 100:.0f}% bright for a dim room" if self.dim < 1 else "")
        else:
            log.info("critter faces: %s on, no face in the picture (camera %s)", label, self.camera)
        self._said, self._said_at = state, now

    def draw(self, found: list, w: int, h: int, now: float):
        """-> a Drawn in the camera's own pixels; an empty one while it looks for a face; None with nothing on (the
        camera then costs nothing extra and isn't searched for faces). Never raises: the engine takes a drawing that
        failed off the camera for good, and a filter that can't be drawn this once should come back on the next."""
        try:
            return self._draw(found, w, h, now)
        except Exception:
            if not self._failed:
                log.exception("critter faces: the filter couldn't be drawn (camera %s)", self.camera)
            self._failed = True
            return None

    def _ask(self, now: float, at: float | None) -> None:
        """How often the finder looks, which is most of what a filter costs: less while every head is still, or gone.
        Only where pictures are held back; else each look counts, and it stays at the most."""
        if at is None or not hasattr(worn, "looks"):
            return
        if now - self.found_at > MISSING_S:
            rate = LOOKS_NONE
        elif self.looks and all(now - look.stirred > CALM_S for look in self.looks.values()):
            rate = LOOKS_CALM
        else:
            rate = LOOKS_MOVING
        worn.looks(self.camera, rate)

    def _draw(self, found: list, w: int, h: int, now: float):
        s = _SETTINGS or in_use(settings())
        name = on_now(s, now)
        beauty, amount = beauty_of(s)
        SEEN["at"] = now
        if not name and not beauty:
            self.status = "no filter on"
            self.looks.clear()
            self._say(now, "", False)
            return None
        kind = kind_of(name)
        label = " and ".join(n for n in (NAMES.get(name), dict(BEAUTY).get(beauty)) if n)
        at = worn.shown(self.camera) if hasattr(worn, "shown") else None  # (an older SprigCast shows the newest picture)
        for key, face in _match(self.looks, found, w, h, now):
            self.looks.setdefault(key, Look()).follow(face, now, w, h, at)
            self.found_at = now
        for key in [k for k, look in self.looks.items() if now - look.seen > HOLD_S + FADE_S]:
            del self.looks[key]
        if self.looks:
            mine = max(self.looks.values(), key=lambda look: look.v.get("tall", 0.0))
            # (not a fruit: it covers the room, and its skin colour round the eyes stays as it is)
            self.dim = 1.0 if kind == "fruit" else dim_for(mine.face.get("room"), self.dim)
        self._say(now, label, bool(self.looks))
        self._ask(now, at)
        if self.looks:
            self.looking_since = float("inf")
        elif now - self.drawn_at > MISSING_S or self.looking_since > now:
            self.looking_since = now
        self.drawn_at = now
        d = drawn.Drawn(w, h)
        if not self.looks:
            self.status = f"{label}: looking for your face"
            return d
        self.status = f"showing {label}"
        if kind == "paint" and not engine_can():
            self.status += " (ears only: face paint needs a newer SprigCast engine)"
        elif kind == "fruit" and not engine_can():
            self.status = f"{NAMES[name]} needs a newer SprigCast engine"
        elif name in SHAPES and not warp_can():
            self.status = f"{NAMES[name]} needs a newer SprigCast engine"
        elif beauty and not beauty_can():
            self.status += f" ({dict(BEAUTY)[beauty]} needs a newer SprigCast engine)"
        ARTWORK.tidy()
        size = _n(s, "size", 100, 60, 160) / 100
        extras = bool(s.get("extras", True))
        if kind == "fruit":
            behind_fruit(d, self.looks.values(), now, str(s.get("background", "black")))
        # a second face in view is a guest, and can wear a filter of their own (user 2026-12-24: "the more filters"). The
        # biggest face is the streamer's. Fruit covers the whole camera, so with fruit on everybody is fruit.
        guest = str(s.get("guest") or "")
        guest = guest if guest in NAMES and guest not in FRUIT and kind != "fruit" else name
        mine = max(self.looks.values(), key=lambda look: look.v.get("tall", 0.0))
        self.face = mine.face
        for look in self.looks.values():
            draw_filter(d, name if look is mine else guest, look, now, size, extras, False, beauty, amount)
        dimmed(d, self.dim)
        return d


WEARERS: dict[str, Wearer] = {}  # camera leaf id -> the filter on it
_CAMERAS: list[str] = []  # the garden's camera leaves, as last seen


def _owner(camera: str) -> str:
    return f"{KIND}/{camera}"


def cameras_of(collection) -> list[str]:
    return [str(s.id) for s in getattr(collection, "sources", None) or [] if getattr(s, "kind", "") == "camera"]


def put_on(cameras: list[str] | None = None) -> list[str]:
    """The filter on the cameras picked in the settings (every camera of the garden for "Any Camera"), and off the
    rest. cameras: the garden's camera leaves, when they're known anew. -> the cameras it's on."""
    if worn is None:
        return []
    if cameras is not None:
        _CAMERAS[:] = cameras
    picked = settings().get("cameras") or []
    wanted = [c for c in _CAMERAS if not picked or c in picked] if settings()["on"] else []  # (off: costs nothing)
    for camera in [c for c in WEARERS if c not in wanted]:
        worn.take_off(_owner(camera))
        del WEARERS[camera]
    for camera in wanted:
        if camera not in WEARERS:
            WEARERS[camera] = Wearer(camera)
            worn.put(_owner(camera), camera, WEARERS[camera].draw)
    return wanted


def camera_shown() -> tuple[str, dict | None]:
    """The camera the filter was last drawn on and the face followed there (the Gallery's Preview): ("", None) for none."""
    for camera, wearer in WEARERS.items():
        if wearer.looks:
            return camera, wearer.face
    return (max(WEARERS, key=lambda c: WEARERS[c].drawn_at), None) if WEARERS else ("", None)


def no_face(now: float) -> bool:
    """A camera with a filter on is being shown, and no face has been found in any of them for a while (the Gallery)."""
    shown = [w for w in WEARERS.values() if now - w.drawn_at < 1.0]
    return bool(shown) and all(now - w.looking_since > NO_FACE_S for w in shown)


# Apps --------------------------------------------------------------------------------------------------------------

def _wear(api, data):
    name = filter_named(str(data.get("face") or ""))
    if name is None:
        raise ApiError("bad_request", "Filters: " + ", ".join(k for k, _ in FILTERS))
    if not settings()["on"]:
        raise ApiError("bad_request", "Critter Faces is off (Tools > Plugins).")
    wear(name, str(data.get("name") or ""), _n(data, "seconds", 30, 1, 3600))
    return {"filter": name}


def _off(api, data):
    with _LOCK:
        PICK.clear()
        WAITING.clear()
    return {}


register_action("faces.wear", "Put on a Critter Faces filter for a while.",
                {"face": "a face (" + ", ".join(k for k, _ in FILTERS) + ")",
                 "seconds": "?how long (30)", "name": "?who picked it"}, _wear)
register_action("faces.off", "Take a viewer's Critter Faces pick off now (your own filter comes back).", {}, _off)


# The gallery -------------------------------------------------------------------------------------------------------

def _open_gallery(window) -> None:
    from sprigcast.app.face_filters_window import open_face_filters

    open_face_filters(window)
