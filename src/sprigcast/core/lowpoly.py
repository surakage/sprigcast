"""A tiny 3D drawer for plugin cards: flat-shaded low-poly shapes seen through a camera, painted with QPainter.

No graphics card and no extra library: shapes are lists of corners and faces (numpy), lit by one sun, sorted far to
near and filled as polygons. It is meant for a scene drawn ONCE and kept as a picture (a hill, a pond: a thousand
faces take a few tens of milliseconds), with the few moving things drawn over it each frame from `Camera.project`.

    scene = Scene()
    scene.add(*box((0, 1, 0), (2, 2, 2)), color=(200, 120, 80))
    scene.draw(p, Camera((0, 30, -60), (0, 0, 0), 38, (0, 0, 1280, 720)))

World units: x right, y up, z away from the viewer.
"""

from __future__ import annotations

import math
import random
from typing import Callable, Sequence

import numpy as np

Rect = tuple[float, float, float, float]
Color = tuple[int, int, int]


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v)
    return v / n if n else v


class Camera:
    """Looks from `eye` at `target`; `fov` is the up-and-down angle in degrees; `rect` (x, y, w, h) is where the
    view lands in the painter's units."""

    def __init__(self, eye, target, fov: float, rect: Rect):
        self.eye = np.asarray(eye, dtype=np.float64)
        self.forward = _unit(np.asarray(target, dtype=np.float64) - self.eye)
        self.right = _unit(np.cross((0.0, 1.0, 0.0), self.forward))
        self.up = np.cross(self.forward, self.right)
        x, y, w, h = rect
        self.centre = (x + w / 2, y + h / 2)
        self.focal = (h / 2) / math.tan(math.radians(fov) / 2)

    def project(self, points) -> tuple[np.ndarray, np.ndarray]:
        """(N, 3) world points -> ((N, 2) painter points, (N,) distance ahead of the camera)."""
        rel = np.atleast_2d(np.asarray(points, dtype=np.float64)) - self.eye
        z = rel @ self.forward
        safe = np.where(z > 0.05, z, 0.05)
        xy = np.stack((self.centre[0] + self.focal * (rel @ self.right) / safe,
                       self.centre[1] - self.focal * (rel @ self.up) / safe), axis=1)
        return xy, z

    def point(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """One world point -> (painter x, painter y, painter units per world unit there)."""
        xy, depth = self.project(((x, y, z),))
        return float(xy[0, 0]), float(xy[0, 1]), float(self.focal / max(0.05, depth[0]))


class Scene:
    """Faces to draw: add shapes, then draw them through a camera."""

    def __init__(self, sun=(-0.45, 0.8, -0.4), ambient: float = 0.5, fog: tuple[Color, float, float] | None = None,
                 seed: int = 7):
        self.sun = _unit(sun)
        self.ambient = ambient
        self.fog = fog  # (colour, starts at this distance, full at this distance)
        self.rng = random.Random(seed)
        self._verts: list[np.ndarray] = []
        self._faces: list[np.ndarray] = []
        self._colors: list[np.ndarray] = []
        self._count = 0

    def add(self, verts, faces, color: Color | Sequence[Color] | np.ndarray = (200, 200, 200),
            vary: float = 0.0) -> None:
        """Corners (N, 3) and faces (F, 4) of corner numbers (a triangle repeats its last corner). `color` is
        one colour or one per face; `vary` nudges each face's brightness by up to that share (a hand-cut look)."""
        verts = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
        faces = np.asarray(faces, dtype=np.int64).reshape(-1, 4)
        colors = np.asarray(color, dtype=np.float64)
        if colors.ndim == 1:
            colors = np.tile(colors, (len(faces), 1))
        if vary:
            nudge = np.array([1 + self.rng.uniform(-vary, vary) for _ in range(len(faces))])
            colors = colors * nudge[:, None]
        self._verts.append(verts)
        self._faces.append(faces + self._count)
        self._colors.append(colors)
        self._count += len(verts)

    def faces(self) -> int:
        return sum(len(f) for f in self._faces)

    def draw(self, p, camera: Camera) -> None:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPen, QPolygonF

        if not self._faces:
            return
        verts = np.concatenate(self._verts)
        faces = np.concatenate(self._faces)
        colors = np.concatenate(self._colors)
        corners = verts[faces]  # (F, 4, 3)
        normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        length = np.linalg.norm(normal, axis=1)
        normal = normal / np.where(length > 0, length, 1.0)[:, None]
        centre = corners.mean(axis=1)
        facing = np.einsum("ij,ij->i", normal, camera.eye - centre)
        normal = np.where(facing[:, None] < 0, -normal, normal)  # both sides are lit the same
        light = self.ambient + (1 - self.ambient) * np.clip(normal @ self.sun, 0.0, 1.0)
        shade = np.clip(colors * light[:, None], 0, 255)
        xy, z = camera.project(verts)
        depth = z[faces].mean(axis=1)
        if self.fog is not None:
            fog_color, near, far = self.fog
            mix = np.clip((depth - near) / max(1e-6, far - near), 0.0, 1.0)[:, None]
            shade = shade * (1 - mix) + np.asarray(fog_color, dtype=np.float64) * mix
        ahead = z[faces].min(axis=1) > 0.5
        order = np.argsort(-depth)
        shade = shade.astype(np.int64)
        points = xy[faces]
        for i in order:
            if not ahead[i]:
                continue
            color = QColor(int(shade[i, 0]), int(shade[i, 1]), int(shade[i, 2]))
            p.setBrush(color)
            p.setPen(QPen(color, 0.7))  # hides the hairline seams between neighbours
            quad = points[i]
            p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in quad]))


# Shapes: each gives (corners, faces) for Scene.add ---------------------------------------------------------------

def box(centre, size) -> tuple[np.ndarray, np.ndarray]:
    cx, cy, cz = centre
    sx, sy, sz = (s / 2 for s in size)
    verts = np.array([(cx + dx * sx, cy + dy * sy, cz + dz * sz)
                      for dy in (-1, 1) for dz in (-1, 1) for dx in (-1, 1)])
    faces = np.array([(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    return verts, faces


def prism(centre, bottom: float, top: float, height: float, sides: int = 6,
          turn: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """A column standing on `centre`: `bottom` and `top` radii (0 at the top makes a cone), with a lid."""
    cx, cy, cz = centre
    ring = [turn + i * 2 * math.pi / sides for i in range(sides)]
    low = [(cx + bottom * math.cos(a), cy, cz + bottom * math.sin(a)) for a in ring]
    high = [(cx + top * math.cos(a), cy + height, cz + top * math.sin(a)) for a in ring]
    verts = np.array(low + high + [(cx, cy + height, cz)])
    faces = [(i, (i + 1) % sides, sides + (i + 1) % sides, sides + i) for i in range(sides)]
    if top > 0:
        faces += [(sides + i, sides + (i + 1) % sides, 2 * sides, 2 * sides) for i in range(sides)]
    return verts, np.array(faces)


def ball(centre, radii, around: int = 10, rings: int = 6) -> tuple[np.ndarray, np.ndarray]:
    """A ball or egg: `radii` is one number or (x, y, z)."""
    rx, ry, rz = (radii, radii, radii) if isinstance(radii, (int, float)) else radii
    cx, cy, cz = centre
    verts = []
    for r in range(rings + 1):
        tilt = math.pi * r / rings
        for a in range(around):
            turn = 2 * math.pi * a / around
            verts.append((cx + rx * math.sin(tilt) * math.cos(turn), cy + ry * math.cos(tilt),
                          cz + rz * math.sin(tilt) * math.sin(turn)))
    faces = []
    for r in range(rings):
        for a in range(around):
            b = (a + 1) % around
            faces.append((r * around + a, r * around + b, (r + 1) * around + b, (r + 1) * around + a))
    return np.array(verts), np.array(faces)


def ground(xs: Sequence[float], zs: Sequence[float],
           height: Callable[[float, float], float]) -> tuple[np.ndarray, np.ndarray]:
    """A sheet over the grid xs by zs, lifted by height(x, z)."""
    verts = np.array([(x, height(x, z), z) for z in zs for x in xs])
    wide = len(xs)
    faces = np.array([(r * wide + c, r * wide + c + 1, (r + 1) * wide + c + 1, (r + 1) * wide + c)
                      for r in range(len(zs) - 1) for c in range(wide - 1)])
    return verts, faces


def ribbon(left: Sequence, right: Sequence) -> tuple[np.ndarray, np.ndarray]:
    """A strip between two lines of points (a road, a banner)."""
    n = len(left)
    verts = np.array(list(left) + list(right))
    faces = np.array([(i, i + 1, n + i + 1, n + i) for i in range(n - 1)])
    return verts, faces


def disc(centre, radius: float, sides: int = 12, gap: float = 0.0, turn: float = 0.0,
         stretch: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """A flat round lying down; `gap` (0 to 1) leaves a wedge out (a lily pad)."""
    cx, cy, cz = centre
    span = 2 * math.pi * (1 - gap)
    count = sides + (1 if gap else 0)
    verts = [(cx, cy, cz)] + [(cx + radius * math.cos(turn + span * i / sides), cy,
                               cz + radius * stretch * math.sin(turn + span * i / sides)) for i in range(count)]
    last = sides if gap else sides
    faces = [(0, 1 + i, 1 + (i + 1) % count, 1 + (i + 1) % count) for i in range(last)]
    return np.array(verts), np.array(faces)


def moved(shape: tuple[np.ndarray, np.ndarray], turn_y: float = 0.0, tilt_z: float = 0.0,
          to=(0.0, 0.0, 0.0), about=(0.0, 0.0, 0.0)) -> tuple[np.ndarray, np.ndarray]:
    """The shape tilted (about z) then turned (about y) around `about`, then moved by `to`."""
    verts, faces = shape
    v = verts - np.asarray(about, dtype=np.float64)
    c, s = math.cos(tilt_z), math.sin(tilt_z)
    v = v @ np.array(((c, s, 0), (-s, c, 0), (0, 0, 1)))
    c, s = math.cos(turn_y), math.sin(turn_y)
    v = v @ np.array(((c, 0, -s), (0, 1, 0), (s, 0, c)))
    return v + np.asarray(about, dtype=np.float64) + np.asarray(to, dtype=np.float64), faces


def tree(scene: Scene, x: float, y: float, z: float, tall: float = 9.0, leaf: Color = (74, 148, 84),
         trunk: Color = (112, 82, 54)) -> None:
    """A little fir: a trunk and three stacked cones."""
    scene.add(*prism((x, y, z), tall * 0.07, tall * 0.05, tall * 0.3, 5), color=trunk, vary=0.06)
    for i, (at, wide) in enumerate(((0.22, 0.34), (0.45, 0.27), (0.66, 0.19))):
        scene.add(*prism((x, y + tall * at, z), tall * wide, 0.0, tall * 0.4, 7, turn=i * 0.4),
                  color=tuple(min(255, c + i * 12) for c in leaf), vary=0.08)


def round_tree(scene: Scene, x: float, y: float, z: float, tall: float = 8.0, leaf: Color = (96, 168, 88),
               trunk: Color = (112, 82, 54)) -> None:
    scene.add(*prism((x, y, z), tall * 0.07, tall * 0.05, tall * 0.5, 5), color=trunk, vary=0.06)
    scene.add(*ball((x, y + tall * 0.68, z), (tall * 0.34, tall * 0.3, tall * 0.34), 7, 4), color=leaf, vary=0.1)


def rock(scene: Scene, x: float, y: float, z: float, size: float = 1.5, color: Color = (150, 150, 144)) -> None:
    verts, faces = ball((x, y + size * 0.3, z), (size, size * 0.6, size * 0.8), 6, 3)
    wobble = np.array([[scene.rng.uniform(-0.18, 0.18) * size for _ in range(3)] for _ in range(len(verts))])
    scene.add(verts + wobble, faces, color=color, vary=0.1)


def shadow(p, camera: Camera, x: float, y: float, z: float, radius: float, strength: int = 70) -> None:
    """A soft dark round on the ground under something."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QRadialGradient

    sx, sy, k = camera.point(x, y, z)
    flat = max(0.2, abs(float(camera.forward[1])))  # how squashed a ground round looks from this camera
    rx, ry = radius * k, radius * k * flat
    glow = QRadialGradient(QPointF(sx, sy), rx)
    glow.setColorAt(0.0, QColor(0, 0, 0, strength))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.save()
    p.translate(sx, sy)
    p.scale(1.0, ry / rx if rx else 1.0)
    p.translate(-sx, -sy)
    p.setPen(QColor(0, 0, 0, 0))
    p.setBrush(glow)
    p.drawEllipse(QPointF(sx, sy), rx, rx)
    p.restore()


def orb(p, sx: float, sy: float, radius: float, color, roll: float | None = None, stripe=None) -> None:
    """A shiny ball at a painter point (a moving thing over the kept scene): a lit side, a dark rim, a glint, and
    with `roll` (radians) a stripe that turns so it reads as rolling."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen, QRadialGradient

    base = QColor(color)
    glow = QRadialGradient(QPointF(sx - radius * 0.35, sy - radius * 0.4), radius * 1.5)
    glow.setColorAt(0.0, base.lighter(150))
    glow.setColorAt(0.45, base)
    glow.setColorAt(1.0, base.darker(190))
    p.setPen(QPen(QColor(20, 16, 10, 150), max(1.0, radius * 0.08)))
    p.setBrush(glow)
    p.drawEllipse(QPointF(sx, sy), radius, radius)
    if roll is not None:
        p.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(sx, sy), radius * 0.96, radius * 0.96)
        p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        band = QColor(stripe) if stripe is not None else base.darker(140)
        band.setAlpha(170)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(band)
        across = math.sin(roll)  # the stripe slides over the ball and narrows at the edges
        wide = radius * 0.42 * abs(math.cos(roll)) + radius * 0.06
        if math.cos(roll) > -0.2:
            p.drawEllipse(QRectF(sx + across * radius * 0.8 - wide / 2, sy - radius, wide, radius * 2))
        p.restore()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 170))
    p.drawEllipse(QPointF(sx - radius * 0.38, sy - radius * 0.42), radius * 0.2, radius * 0.14)
