"""Critter Faces: face filters of our own that follow your face on the webcam (user 2026-12-23: "is it possible to
create a snapchat plugin that tracks your face and turn on filters like snapchat?"). Our own name; the art is ours, and
the fruit are free CC0 scans of real ones (tools/critter_art/models/fruit_scan.py lists them).

Add Critter Faces (+ → Plugins → Critter Faces) to the blooms it should show on: it gets its own sprig filling the
canvas, on top, and stays see-through. Pick a filter and it sits on your face, turning and tilting with your head:

    Sloth Face, Bunny, Bear Cub, Fox, Marigold Crown, Round Specs, Heart Eyes, Toadstool Hat, Leaf Mask,
    Sparkle Glow, and the fruit you become: Banana, Apple, Lemon, Lime, Pear, Pomegranate, Kiwi, Onion

How they're made (user 2026-12-23: "this need a deep dive rework and research on face filters"):
- Face paint (Sloth Face, Bunny, Bear Cub, Fox) is painted on a face map and stretched by the engine over the 468
  points the face finder tracks, so it sits on your own eyes, nose and mouth and bends when you talk or smile. It takes
  your face's own light and shadow, measured against your face's average, so it reads the same on every skin.
- Ears grow from the top of your head and bounce a little; hats, specs and masks are worn at your eyes.
- Fruit ("turn the streamer into the fruit", "a floating banana"): a plain colour, or your own room without you, covers
  your camera, a scan of a real fruit floats where you were, whole and matte, and your own eyes, brows and mouth go on it, so
  it talks and blinks as you do. It follows, tilts and turns with your head.
- Every filter reacts: talking, opening wide or blinking sets something off (a yawn of Zs, a carrot to munch, a roar,
  swirling leaves, petals and a butterfly, a glint, floating hearts, glowing spores, fireflies, a burst of sparkles).
- Steady: a One Euro filter keeps the filter still while you hold still and quick when you move.

Skin (user 2026-12-23: "got to be considerate about skin color"): opaque paint only (nothing see-through that only
shows on light skin); lines on the skin (the Bunny's whiskers) are dark on light skin and cream on deep skin, picked
from the skin the camera sees; your own eyes and mouth always show, with an ink ring round the eyes.

    Filter               the one on now (None: off)
    Behind the Fruit     Black, Green, Blue, or My Room (the room behind you, a soft guess where the camera never saw it)
    Chat Can Pick        viewers type !face <name> (or !face for the list) for Leaves (the Chat Bot's points)
    Each Pick Costs      Leaves a pick costs (200)
    Reward               a channel point reward from Tools → Rewards (one that asks for text): the viewer types a
                         filter's name, or anything else for a surprise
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
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.chat.feed import FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, painted
from sprigcast.core.source import Source, register
from sprigcast.events import EVENTS

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_faces", "name": "Critter Faces", "version": 70, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "A webcam (SprigCast's face finder)",
          "about": "Face filters of our own that follow your face: critters, hats, specs, sparkles and talking fruit.",
          "new": "New: Critter Faces, with chat and channel point picks."}

KIND = "critter_faces"
W, H = 1920, 1080
FILTERS = (("sloth", "Sloth Face"), ("bunny", "Bunny"), ("bear", "Bear Cub"), ("fox", "Fox"),
           ("flowers", "Marigold Crown"), ("glasses", "Round Specs"), ("hearts", "Heart Eyes"),
           ("mushroom", "Toadstool Hat"), ("mask", "Leaf Mask"), ("sparkle", "Sparkle Glow"),
           ("banana", "Banana"), ("apple", "Apple"), ("lemon", "Lemon"), ("lime", "Lime"), ("pear", "Pear"),
           ("pomegranate", "Pomegranate"), ("kiwi", "Kiwi"), ("onion", "Onion"))
NAMES = dict(FILTERS)
FRUIT = ("banana", "apple", "lemon", "lime", "pear", "pomegranate", "kiwi", "onion")
DEEP = {"bunny"}          # filters with lines on the skin: a cream-lined copy for deep skin ("<name>@deep")
DEEP_BELOW = 0.5          # the finder's "skin" (cheek lightness) below this takes the cream lines
HOLD_S, FADE_S = 0.5, 0.4  # a lost face: the filter stays put, then fades
MOST_FACES = 2
MODS = {"moderator", "broadcaster", "owner"}

ART = Path(__file__).parent / "assets" / "critter_faces"


def _art_folder() -> Path:
    if ART.exists():
        return ART
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "critter_faces"


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


# The pictures (tools/critter_art/models/face_filters.py, fruit_scan.py, packed by face_pack.py) ----------------

class _Art:
    """faces.json and the pictures it names, read once (QImages, sent to the graphics card once by their keys)."""

    def __init__(self):
        self._info: dict | None = None
        self._images: dict[str, Any] = {}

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
        return self._images[file]


ARTWORK = _Art()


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
            p.setBrush(QColor("#ffb11f"))
            p.drawEllipse(QRectF(8, 16, 38, 50))
            p.drawEllipse(QRectF(50, 16, 38, 50))
            p.setBrush(QColor(INK))
            p.drawRoundedRect(QRectF(44, 18, 8, 60), 4, 4)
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
LEFT_EYE = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)
RIGHT_EYE = (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466)
LIPS = (61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185)


class OneEuro:
    """The One Euro filter (Casiez, Roussel and Vogel, 2012) over an array of numbers."""

    def __init__(self, min_cut: float = 1.2, beta: float = 0.02, d_cut: float = 1.0):
        self.min_cut, self.beta, self.d_cut = min_cut, beta, d_cut
        self.x = self.dx = None
        self.t = 0.0

    @staticmethod
    def _a(cut: float, dt: float) -> float:
        r = 2 * math.pi * cut * dt
        return r / (r + 1)

    def __call__(self, x: np.ndarray, t: float) -> np.ndarray:
        x = np.asarray(x, np.float32)
        if self.x is None or self.x.shape != x.shape:
            self.x, self.dx, self.t = x, np.zeros_like(x), t
            return x
        dt = max(1e-3, t - self.t)
        self.t = t
        self.dx = self.dx + self._a(self.d_cut, dt) * ((x - self.x) / dt - self.dx)
        r = 2 * math.pi * (self.min_cut + self.beta * np.abs(self.dx)) * dt  # quicker the faster it moves
        self.x = self.x + (r / (r + 1)) * (x - self.x)
        return self.x


class Look:
    """One face as the filter follows it: where its head is (top, up, right, face height and width, eyes, mouth),
    its mesh when there is one, how open the mouth is, blinks, and how light the skin is."""

    def __init__(self):
        self.points = OneEuro()
        self.mesh_f = OneEuro()
        self.mesh: np.ndarray | None = None
        self.v: dict[str, Any] = {}
        self.seen = float("-inf")
        self.started = 0.0
        self.blink_at = float("-inf")
        self.roll_speed = 0.0
        self.ear_lag = 0.0
        self.face: dict = {}
        self.yaw = 0.0  # degrees, to the right of the picture

    def follow(self, face: dict, now: float, w: int, h: int) -> None:
        fresh = not self.v or now - self.seen > HOLD_S + FADE_S
        if fresh:
            self.points, self.mesh_f, self.started = OneEuro(), OneEuro(), now
        self.face = face
        mesh = face.get("mesh")
        if mesh and len(mesh) == 468:
            m = self.mesh_f(np.array([(p[0] * w, p[1] * h, p[2] * w) for p in mesh], np.float32), now)
            self.mesh = m
            eyes = np.array([m[list(LEFT_EYE), :2].mean(0), m[list(RIGHT_EYE), :2].mean(0)])
            top, chin = m[TOP, :2], m[CHIN, :2]
            width = float(np.linalg.norm(m[RIGHT_SIDE, :2] - m[LEFT_SIDE, :2]))
            mouth = m[list(LIPS), :2].mean(0)
            a, b = sorted((m[LEFT_SIDE], m[RIGHT_SIDE]), key=lambda p: p[0])  # the far side of a turned head is deeper
            self.yaw = math.degrees(math.atan2(float(b[2] - a[2]), max(1.0, float(np.linalg.norm(b[:2] - a[:2])))))
        else:
            self.mesh = None
            raw = [face["eyes"][0], face["eyes"][1], face.get("top"), face.get("chin"), face.get("mouth")]
            (lx, ly), (rx, ry) = raw[0], raw[1]
            gap = math.hypot((rx - lx) * w, (ry - ly) * h)
            mid = np.array([(lx + rx) / 2 * w, (ly + ry) / 2 * h])
            up0 = np.array([(ry - ly) * h, -(rx - lx) * w]) / max(1e-6, gap)  # 90° from the eye line
            top = np.array(raw[2]) * (w, h) if raw[2] else mid + up0 * gap * 0.95
            chin = np.array(raw[3]) * (w, h) if raw[3] else mid - up0 * gap * 1.75
            mouth = np.array(raw[4]) * (w, h) if raw[4] else mid - up0 * gap * 0.95
            eyes = np.array([[lx * w, ly * h], [rx * w, ry * h]])
            yaw = math.radians(max(-60.0, min(60.0, float(face.get("yaw", 0.0)))))
            width = float(np.linalg.norm(top - chin)) * 0.82 * max(0.5, math.cos(yaw))
        flat = self.points(np.concatenate([eyes.ravel(), top, chin, mouth, [width]]), now)
        eyes, top, chin, mouth, width = flat[:4].reshape(2, 2), flat[4:6], flat[6:8], flat[8:10], float(flat[10])
        up = top - chin
        tall = float(np.linalg.norm(up)) or 1.0
        up = up / tall
        right = np.array([-up[1], up[0]])
        if right @ (eyes[1] - eyes[0]) < 0:
            right = -right
        roll = math.atan2(right[1], right[0])
        if self.v:
            self.roll_speed = (roll - self.v["roll"]) / max(1e-3, now - self.seen)
        eo = face.get("eye_open") or (1.0, 1.0)
        if min(eo) < 0.3 and now - self.blink_at > 0.6:
            self.blink_at = now
        old_open = self.v.get("open", 0.0)
        self.v = {"top": top, "chin": chin, "up": up, "right": right, "tall": tall, "wide": width, "eyes": eyes,
                  "mid": eyes.mean(0), "gap": float(np.linalg.norm(eyes[1] - eyes[0])), "mouth": mouth,
                  "roll": roll, "turn": max(0.55, min(1.0, width / (tall * 0.82))),
                  "open": old_open + (float(face.get("mouth_open", 0.0)) - old_open) * 0.7,
                  "skin": float(face.get("skin", 0.6))}
        self.seen = now

    def fade(self, now: float) -> float:
        lost = now - self.seen
        if lost <= HOLD_S:
            return min(1.0, (now - self.started) / 0.25)
        return max(0.0, 1 - (lost - HOLD_S) / FADE_S)


def _match(looks: dict, faces: list[dict], w: int, h: int) -> list:
    """Each face to the look that followed it (by the finder's id, else the nearest)."""
    out = []
    for face in faces[:MOST_FACES]:
        if "eyes" not in face:
            continue
        key = face.get("id")
        if key is None:
            (lx, ly), (rx, ry) = face["eyes"]
            at = np.array([(lx + rx) / 2 * w, (ly + ry) / 2 * h])
            near = min(((k, float(np.linalg.norm(lk.v["mid"] - at))) for k, lk in looks.items() if lk.v),
                       key=lambda kv: kv[1], default=None)
            key = near[0] if near and near[1] < 200 else f"n{len(looks)}"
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

PAINT = ("sloth", "bunny", "bear", "fox")
BACKGROUNDS = {"black": (0, 0, 0), "green": (0, 177, 64), "blue": (0, 71, 187)}  # (the usual screen green and blue)
PROPS = ("flowers", "glasses", "hearts", "mushroom", "mask", "sparkle")
EARS = {"bunny": (0.17, 0.17, 1.0, 5.0), "fox": (0.3, 0.15, 0.62, 3.0), "sloth": (0.36, 0.09, 0.38, 3.0),
        "bear": (0.42, 0.12, 0.3, 3.0)}  # spread, lift (shares of the face's height), height, bounce (degrees)


def kind_of(name: str) -> str:
    return "paint" if name in PAINT else "fruit" if name in FRUIT else "props"


def engine_can() -> bool:
    """Whether this computer's engine draws on faces (paint, the streamer's own eyes and mouth, the room over them)."""
    return drawn.wanted() and drawn.FACES


def draw_filter(d, name: str, look: Look, now: float, size: float = 1.0, extras: bool = True,
                preview: bool = False) -> bool:
    """The filter on one face into a Drawn. False when its pictures aren't there."""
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
    if kind == "paint":
        _ears(d, name, look, t, size, extras)
        paint = info["paint"].get(f"{name}@deep" if name in DEEP and v["skin"] < DEEP_BELOW else name)
        if look.mesh is not None and paint and engine_can():
            d.face_paint(f"cf:{paint}", ARTWORK.image(paint), look.face, look.mesh)
    elif kind == "fruit":
        _fruit(d, name, look, t if extras else 0.0, size, info, preview)
    else:
        _prop(d, name, look, size, info)
    if extras:
        d.save()
        d.translate(float(v["mid"][0]), float(v["mid"][1]))
        d.rotate(math.degrees(v["roll"]))
        d.scale(v["gap"] * size, v["gap"] * size)  # from here: units of the eye gap, x across, y down the face
        react(d, name, look, t, now)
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


def _ears(d, name: str, look: Look, t: float, size: float, extras: bool) -> None:
    """Ears grow from the top of the head, either side of its middle line, sized to the face (never measured from the
    eyes: user 2026-12-23 "bunny ears is not aligned properly"). They bounce a little and lag when you turn."""
    v = look.v
    spread, lift, tall, swing = EARS.get(name, (0.3, 0.1, 0.4, 3.0))
    crown = v["top"] + v["up"] * v["tall"] * lift
    ears = ARTWORK.info()["ears"].get(name, ())
    whole = 1.0  # ears stay whole: shorter when there's no room above the head (user 2026-12-23: "bunny ears is clipped")
    for ear in ears:
        root = crown + v["right"] * ear["side"] * spread * v["tall"] * size * v["turn"]
        reach = tall * v["tall"] * size * ear["pivot"][1] / max(1, ear["box"][3]) * 1.04
        whole = min(whole, max(0.35, (float(root[1]) - 4) / max(1.0, reach)))
    look.ear_lag += (max(-0.35, min(0.35, -look.roll_speed * 0.12)) - look.ear_lag) * 0.25
    for ear in ears:
        image = ARTWORK.image(ear["file"])
        if image is None:
            continue
        side = ear["side"]
        k = tall * v["tall"] * size * whole / max(1, ear["box"][3])
        angle = 0.0
        if extras:
            angle = side * swing * math.sin(t * 9.0 + side) + math.degrees(look.ear_lag) * 0.6
            if name == "fox" and (t % 3.2) < 0.25:  # a quick flick
                angle -= side * 14 * math.sin(math.pi * (t % 3.2) / 0.25)
        at = crown + v["right"] * side * spread * v["tall"] * size * v["turn"]
        _image_at(d, f"cf:{ear['file']}:{side}", image, at, ear["pivot"], k, math.degrees(v["roll"]) + angle, v["turn"])


def _prop(d, name: str, look: Look, size: float, info: dict) -> None:
    prop = info["props"].get(name)
    if not prop:
        return
    v = look.v
    k = v["gap"] / max(0.6, v["turn"]) * size / prop["gap"]
    _image_at(d, f"cf:{prop['file']}", ARTWORK.image(prop["file"]), v["mid"], prop["eyes"], k,
              math.degrees(v["roll"]), v["turn"])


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


def _fruit(d, name: str, look: Look, t: float, size: float, info: dict, preview: bool = False) -> None:
    """The fruit floats where the streamer was, turned as their head is (a picture for every few degrees, one fading
    into the next), with their own eyes, brows and mouth on it. The Preview has no camera: a stand-in's go on it."""
    fruit = info["fruit"].get(name)
    if not fruit or (not preview and (look.mesh is None or not engine_can())):
        return
    v, face = look.v, look.face
    bw, bh = fruit["box"]
    k = fruit["tall"] * v["tall"] * size / bh
    middle = (v["mid"] + v["mouth"]) / 2
    at = middle + v["up"] * v["tall"] * (0.17 + 0.03 * math.sin(t * 2.4))
    if leaf := face.get("leaf"):  # whole, on the camera's own picture
        top, bottom = (f(y for _, y in leaf) * d.height for f in (min, max))
        k = min(k, 0.9 * (bottom - top) / bh)
        half, room = bh * k / 2, bottom - top
        at[1] = min(max(float(at[1]), top + half - room * 0.05), bottom - half + room * 0.1)
    turns = sorted(int(a) for a in fruit["turns"])
    yaw = max(turns[0], min(turns[-1], look.yaw))
    near = max(a for a in turns if a <= yaw)
    after = min((a for a in turns if a > yaw), default=near)
    was, degrees, pivot = d.opacity(), math.degrees(v["roll"]), (bw / 2, bh / 2)
    for a, share in ((near, 1.0), (after, (yaw - near) / max(1, after - near))):
        if share > 0.02:
            file = fruit["turns"][str(a)]
            d.opacity(was * share)
            _image_at(d, f"cf:{file}", ARTWORK.image(file), at, pivot, k, degrees)
    d.opacity(was)
    # the face goes round the fruit with the turn, and sits on it the size the fruit has room for
    turn = math.radians(yaw)
    dx = (fruit["face"][0] + math.sin(turn) * fruit["body"] * 0.36 - pivot[0]) * k
    dy = (fruit["face"][1] - pivot[1]) * k
    spot = at + v["right"] * dx - v["up"] * dy
    s = fruit["fit"] * fruit["body"] * k / (v["gap"] / max(0.6, math.cos(turn)) * 1.75)
    if preview:
        parts = info["stand_in"]["parts"]
        (ex, ey), (mx, my) = parts["eyes"], parts["mouth"]
        _image_at(d, "cf:parts", ARTWORK.image(parts["file"]), spot, ((ex + mx) / 2, (ey + my) / 2),
                  s * v["gap"] / parts["gap"], degrees)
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


def react(d, name: str, look: Look, t: float, now: float) -> None:
    """The filter's moving extras (user 2026-12-23), in eye-gap units about the eyes' middle."""
    op = look.v.get("open", 0.0)
    talk = min(1.0, max(0.0, (op - 0.08) / 0.12))
    if name == "sloth" and talk:
        for i in range(3):
            u = (t * 0.8 + i / 3) % 1
            _put(d, "z", 1.0 + u * 0.8, -0.2 - u * 1.2, 0.3 + 0.3 * u, -12, talk * (1 - u * 0.6))
    elif name == "bunny" and talk:
        _put(d, "carrot", 0.42, 1.25, 0.75, 8 * math.sin(t * 18), talk)
    elif name == "bear" and op > 0.18:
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
    elif name == "glasses":
        u = (t % 2.5) / 0.5
        if u < 1:
            for s in (-0.5, 0.5):
                _put(d, "glint", s - 0.25 + 0.5 * u, 0, 0.5 * math.sin(math.pi * u) + 0.05, 30, 0.9)
    elif name == "hearts" and talk:
        for i in range(5):
            u = (t * 0.7 + i / 5) % 1
            _put(d, "heart", (i - 2) * 0.35 + 0.2 * math.sin(u * 7 + i), 1.2 - u * 3, 0.25 + 0.3 * u, 0,
                 talk * (1 - u * 0.5))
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
PICK: dict[str, Any] = {}  # a viewer's pick on now: {"name", "by", "until"}
_SETTINGS: dict[str, Any] = {}
_CHAT = {"version": -1, "seen": None, "last": float("-inf")}
REWARD = community.OwnReward("Critter Face", 300, "Type a filter: sloth, bunny, bear, fox, banana... (or anything for a surprise)",
                             ask_text=True)


def filter_named(text: str) -> str | None:
    """A filter from what a viewer typed ("sloth", "Sloth Face", "heart eyes"...); None when nothing fits."""
    words = " ".join(str(text or "").lower().replace("!face", " ").split())
    if not words:
        return None
    for key, label in FILTERS:
        if words in (key, label.lower()) or words.split()[0] in (key, label.lower().split()[0]):
            return key
    return None


def wear(name: str, by: str = "", seconds: float | None = None, now: float | None = None) -> None:
    """A filter goes on for a while (a viewer's pick), then the streamer's own comes back."""
    now = time.monotonic() if now is None else now
    seconds = _n(_SETTINGS, "pick_s", 30, 5, 600) if seconds is None else seconds
    with _LOCK:
        PICK.update(name=name, by=str(by)[:40], until=now + seconds)


def on_now(settings: dict[str, Any], now: float | None = None) -> str:
    """The filter showing: a viewer's pick while it lasts, else the streamer's own ("" for none)."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        if PICK and now < PICK["until"]:
            return PICK["name"]
        PICK.clear()
    name = str(settings.get("filter") or "")
    return name if name in NAMES else ""


def _say(text: str) -> None:
    if _SETTINGS.get("say_chat", True):
        community.say(text)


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
        return ""
    if not settings.get("chat_pick", True):
        return ""
    name = filter_named(words)
    if name is None:
        return f"@{message.user} there's no {words[:30]} filter. Type !face for the list."
    wait = _n(settings, "wait_s", 10, 0, 600)
    if not is_mod and now - _CHAT["last"] < wait:
        return ""
    if not is_mod:
        why = viewer_requests.charge(chat_bot.viewer_key(message), int(_n(settings, "cost", 200, 0, 10_000_000)))
        if why:
            return f"@{message.user} {why}"
    _CHAT["last"] = now
    wear(name, message.user, now=now)
    return f"{message.user} gave the streamer {NAMES[name]}!"


def read_chat(api, now: float) -> None:
    """!face in chat, on the UI thread once a second (only while Critter Faces is added)."""
    settings = community.settings_of(api, KIND, CritterFacesSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        return
    _SETTINGS.update(settings)
    REWARD.ensure(picked=settings.get("reward_id"))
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
            _say(reply)
    _CHAT["seen"] = newest


def heard(event) -> str | None:
    """A redemption of the picked reward: its text picks the filter (or a surprise)."""
    settings = dict(_SETTINGS)
    if not settings or event.kind != "redeem" or event.platform != "twitch" or not REWARD.id \
            or event.reward_id != REWARD.id:
        return None
    if why := community.gated(event, KIND, REWARD):
        return why
    name = filter_named(event.text) or random.choice([k for k, _ in FILTERS])
    REWARD.settle(event.ref, True)
    wear(name, event.user)
    _say(f"{event.user} gave the streamer {NAMES[name]}!")
    return name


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


# The leaf --------------------------------------------------------------------------------------------------------

def _stand_in(d, name: str) -> Look:
    """The Preview's cartoon person (no camera needed), wearing the filter's paint; the fruit takes their place."""
    info = ARTWORK.info()["stand_in"]
    px, k = info["size"], 800 / info["size"]
    left, top = (W - px * k) / 2, H - px * k

    def spot(p):
        return ((left + p[0] * k) / W, (top + p[1] * k) / H)

    if kind_of(name) != "fruit":
        file = info["wearing"].get(name) or info["file"]
        d.image(f"cf:{file}", ARTWORK.image(file), left, top, px * k, px * k)
    look = Look()
    look.follow({"eyes": tuple(spot(p) for p in info["eyes"]), "top": spot(info["top"]), "chin": spot(info["chin"]),
                 "mouth": spot(info["mouth"]), "mouth_open": 0.2, "skin": 0.6}, 0.0, W, H)
    look.started = -1.0
    return look


@register(KIND)
class CritterFacesSource(Source):
    label = "Critter Faces"
    defaults = {"filter": "sloth", "background": "black", "chat_pick": True, "cost": 200, "reward_id": "", "pick_s": 30, "wait_s": 10,
                "size": 100, "extras": True, "say_chat": True}
    ranges = {"cost": (0, 10_000_000, 50, ""), "pick_s": (5, 600, 5, "s"), "wait_s": (0, 600, 1, "s"),
              "size": (60, 160, 5, "%")}
    choices = {"filter": (("", "None"),) + FILTERS,
               "background": (("black", "Black"), ("green", "Green"), ("blue", "Blue"), ("room", "My Room"))}
    labels = {"filter": "Filter", "background": "Behind the Fruit", "chat_pick": "Chat Can Pick (!face)", "cost": "Each Pick Costs",
              "reward_id": "Reward", "pick_s": "A Pick Lasts", "wait_s": "Wait Between Picks", "size": "Size",
              "extras": "Moving Extras", "say_chat": "Say Each Pick In Chat"}
    cards = (("Filter", ("filter", "background", "size", "extras")), ("Viewers", ("chat_pick", "cost", "reward_id", "pick_s", "wait_s",
                                                                  "say_chat")))
    steps = (("Your Filter", ("filter", "background", "size", "extras")),
             ("Viewers Pick", ("chat_pick", "cost", "reward_id", "pick_s", "wait_s", "say_chat")))
    step_platforms = {}
    reward_picks = {"reward_id": ("twitch", lambda: REWARD)}  # picked from Tools → Rewards
    sleeps = True
    own_sprig = (W, H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        s = {**cls.defaults, **settings}
        name = str(s.get("filter") or "sloth")
        if simulation == "twitch:redeem":
            name = "apple"
        image, p = painted.canvas(W, H, detail)
        try:
            d = drawn.Drawn(W, H)
            name = name if name in NAMES else "sloth"
            if name in FRUIT and (colour := BACKGROUNDS.get(str(s.get("background")))):
                d.fill((*colour, 255), 0, 0, W, H)
            draw_filter(d, name, _stand_in(d, name), 0.6, _n(s, "size", 100, 60, 160) / 100,
                        bool(s.get("extras", True)), preview=True)
            from PySide6.QtCore import QRectF

            p.drawImage(QRectF(0, 0, W, H), d.paint())
        finally:
            p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:redeem", "A Viewer Picks Apple", "twitch"), ("chat:face", "!face bunny In Chat", "")]

    def simulate(self, simulation: str) -> bool:
        if simulation == "twitch:redeem":
            wear("apple", "Moplet", 10)
            return True
        if simulation == "chat:face":
            wear("bunny", "Fern", 10)
            return True
        return False

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._looks: dict[Any, Look] = {}
        self._empty_sent = False
        self.status = "no filter on"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        from sprigcast.core import faces

        now = time.monotonic()
        name = on_now({**self.defaults, **self.settings}, now)
        if not name:
            self.status = "no filter on"
            self._looks.clear()
            return self._empty()
        kind = kind_of(name)
        # the finder looks at the camera only while a filter is on, with the face mesh for paint and fruit
        faces.want(1.5, now, detail=kind != "props")
        for key, face in _match(self._looks, faces.latest(now=now), W, H):
            self._looks.setdefault(key, Look()).follow(face, now, W, H)
        for key in [k for k, look in self._looks.items() if now - look.seen > HOLD_S + FADE_S]:
            del self._looks[key]
        if not self._looks:
            self.status = f"{NAMES[name]}: looking for your face"
            return self._empty()
        self.status = f"showing {NAMES[name]}"
        if kind == "paint" and not engine_can():
            self.status += " (ears only: face paint needs a newer SprigCast engine)"
        elif kind == "fruit" and not engine_can():
            self.status = f"{NAMES[name]} needs a newer SprigCast engine"
        self._empty_sent = False
        size = _n(self.settings, "size", 100, 60, 160) / 100
        extras = bool(self.settings.get("extras", True))
        d = drawn.Drawn(W, H)
        if kind == "fruit":
            behind_fruit(d, self._looks.values(), now, str(self.settings.get("background", "black")))
        for look in self._looks.values():
            draw_filter(d, name, look, now, size, extras)
        return d if drawn.wanted() else d.picture()

    def _empty(self):
        if self._empty_sent:
            return None
        self._empty_sent = True
        return painted.clear_frame(W, H)


# Apps --------------------------------------------------------------------------------------------------------------

def _wear(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Critter Faces first (+ → Plugins → Critter Faces).")
    name = filter_named(str(data.get("face") or ""))
    if name is None:
        raise ApiError("bad_request", "Filters: " + ", ".join(k for k, _ in FILTERS))
    wear(name, str(data.get("name") or ""), _n(data, "seconds", 30, 1, 3600))
    return {"filter": name}


def _off(api, data):
    with _LOCK:
        PICK.clear()
    return {}


register_action("faces.wear", "Put on a Critter Faces filter for a while.",
                {"face": "a face (sloth, bunny, bear, fox, flowers, glasses, hearts, mushroom, mask, sparkle, "
                           "banana, apple, lemon, lime, pear, pomegranate, kiwi, onion)",
                 "seconds": "?how long (30)", "name": "?who picked it"}, _wear)
register_action("faces.off", "Take a viewer's Critter Faces pick off now (your own filter comes back).", {}, _off)
