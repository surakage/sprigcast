"""A store plugin's animation as a list of pictures to draw, not a painted picture (docs/native-engine.md, phase 6).

A source's video_frame may hand back a Drawn instead of a frame: the same calls as a QPainter (save, translate,
rotate, scale, opacity, clip, draw a picture, fill a box), but nothing is painted. With the native engine, the
pictures (the art) go to the graphics card once, and each frame only says where each one goes: the engine draws
them (sc_engine_source_draws), so an animation costs Python a few microseconds a frame instead of a QPainter
painting the whole box (which holds Python's lock all the while). Python's compositor gets the same list painted
with a QPainter (Drawn.picture), the way the plugin painted it before.

    d = drawn.Drawn(W, H)
    d.save(); d.translate(cx, cy); d.rotate(5); d.opacity(0.8)
    d.image("card", card_qimage, -w / 2, -h / 2, w, h)      # a picture: its key names it (same key, same art)
    d.restore()
    d.fill((38, 30, 26, 240), x, y, w, h)                    # a box of one colour
    return d

On faces (while FACES is True), with a face from core/faces.py asked for with detail:

    d.face_paint("fox", face_map_qimage, face, points)        # a flat face map stretched over the face
    d.hide_person(face)                                      # the streamer covered with the room behind them...
    d.image("tomato", tomato_qimage, x, y, w, h)
    d.face_parts(face, points, tint=(226, 72, 58))           # ...and their own live eyes and mouth on the fruit

Art is told apart by its key and its QImage's cacheKey: a new picture under the same key is sent again.
Transforms: translate, rotate and scale in any order, as long as a picture isn't skewed (scale then rotate keeps
it a rectangle). A clip box is in the box's own units and is kept for pictures that aren't turned.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

ENGINE = False  # the native engine draws lists (render/native_bridge.py sets it): plugins may hand one over
MARQUEE = False  # ...and slides a list's moving part itself (Engine.source_marquee, Oak PR 1595): see Marquee


FACES = False  # ...and draws on faces: Drawn.face_paint, face_parts and hide_person do nothing without it
BEAUTY = False  # ...and touches faces up: Drawn.face_beauty
WARP = False  # ...and reshapes them: Drawn.face_warp, face_beauty's `moved`
FACE_POINTS = 468


def slides() -> bool:
    """Whether a source may hand over a Marquee: the engine slides it, so Python sends it only when it changes."""
    return ENGINE and MARQUEE


def wanted() -> bool:
    """Whether a source should hand over a Drawn rather than paint (the native engine is drawing)."""
    return ENGINE


@dataclass
class Place:
    """One picture drawn: `image` (a QImage) into the box x, y, w, h of the coordinates `transform` maps onto the
    source's box (m11, m12, m21, m22, dx, dy, as QTransform's: x' = m11 x + m21 y + dx), the part `src` (x, y, w,
    h in the picture's pixels, None: all of it)."""

    key: str
    image: object
    x: float
    y: float
    w: float
    h: float
    src: tuple[float, float, float, float] | None
    transform: tuple[float, float, float, float, float, float]
    opacity: float
    clip: tuple[float, float, float, float] | None


@dataclass
class OnFace:
    """Something drawn on a face, or for one (sprigcore.FACE_PAINT, FACE_PARTS, FACE_HIDE, FACE_BEAUTY or
    FACE_WARP), before the list's place number `before`."""

    kind: int
    before: int
    camera: str
    canvas: str
    points: np.ndarray             # 468 x (x, y, z) in the source's box (a hidden person: the leaf's 4 corners)
    seen: np.ndarray | None        # the same points on the camera's leaf, 0 to 1
    skin: float
    opacity: float
    key: str = ""
    image: object = None
    light: float = 0.0
    soft: float = 0.0
    tint: tuple[float, float, float] = (0.0, 0.0, 0.0)
    amount: float = 0.0
    came_from: np.ndarray | None = None  # a warp: where each point was before it was moved, x, y


_SOLID: dict[tuple, object] = {}


def solid(rgba: tuple[int, int, int, int]):
    """A small picture of one colour (premultiplied), for fill()."""
    found = _SOLID.get(rgba)
    if found is None:
        from PySide6.QtGui import QColor, QImage

        found = QImage(4, 4, QImage.Format.Format_ARGB32_Premultiplied)
        found.fill(QColor(*rgba))
        if len(_SOLID) > 64:
            _SOLID.clear()
        _SOLID[rgba] = found
    return found


def disc(rgba: tuple[int, int, int, int], size: int = 32):
    """A soft-edged disc of one colour filling a square picture `size` pixels wide, for drawEllipse() (made at the
    size it's shown, its edge stays as smooth as QPainter's)."""
    size = max(2, int(size))
    key = ("disc", rgba, size)
    found = _SOLID.get(key)
    if found is None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter

        found = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        found.fill(Qt.GlobalColor.transparent)
        p = QPainter(found)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*rgba))
        p.drawEllipse(QRectF(0, 0, size, size))
        p.end()
        if len(_SOLID) > 64:
            _SOLID.clear()
        _SOLID[key] = found
    return found


def flipped(image):
    """`image` the other way round, left to right."""
    from PySide6.QtCore import Qt

    return image.flipped(Qt.Orientation.Horizontal) if hasattr(image, "flipped") else image.mirrored(True, False)


class Parts:
    """The parts of a card that a QPainter draws (its words, a bar, a burst), each kept as a small picture and
    painted again only when what it shows changes: a card that was painted whole becomes a Drawn part by part, and
    looks the same (Critter Catch, user 2026-12-30). One for each source; used by one thread at a time."""

    def __init__(self):
        self._kept: dict[str, tuple] = {}  # a part's name -> (what it shows, its picture, x, y, width, height)
        self._used: set[str] = set()

    def put(self, d: "Drawn", name: str, shows, box: tuple[float, float, float, float], detail: float, paint) -> None:
        """paint(p), in d's coordinates now, inside box (x0, y0, x1, y1), at `detail` pixels a unit. shows: painted
        again when this changes (None: every time)."""
        k = detail if detail > 0 else 1.0
        x0, y0 = math.floor(box[0] * k), math.floor(box[1] * k)  # (on whole pixels, so it lands as sharp as painted)
        x1, y1 = math.ceil(box[2] * k), math.ceil(box[3] * k)
        if x1 <= x0 or y1 <= y0:
            return
        shows = None if shows is None else (shows, x0, y0, x1, y1, k)
        self._used.add(name)
        kept = self._kept.get(name)
        if kept is None or shows is None or kept[0] != shows:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QImage, QPainter

            image = QImage(x1 - x0, y1 - y0, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            for hint in (QPainter.RenderHint.Antialiasing, QPainter.RenderHint.TextAntialiasing,
                         QPainter.RenderHint.SmoothPixmapTransform):
                p.setRenderHint(hint)
            p.translate(-x0, -y0)
            p.scale(k, k)
            try:
                paint(p)
            finally:
                p.end()
            kept = self._kept[name] = (shows, image, x0 / k, y0 / k, (x1 - x0) / k, (y1 - y0) / k)
        # (named by its picture too: a new one never shows for a moment in the last one's place)
        d.image(f"{name}:{kept[1].cacheKey()}", *kept[1:])

    def done(self) -> None:
        """The list is finished: parts it didn't use are let go."""
        for name in set(self._kept) - self._used:
            del self._kept[name]
        self._used.clear()

    def clear(self) -> None:
        self._kept.clear()


_IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


class Drawn:
    # The transform is kept as six numbers, not a QTransform: a list of a few hundred pictures a frame (Now
    # playing's sliding words) spent most of its time crossing into Qt for each point.

    def __init__(self, width: int, height: int):
        self.width, self.height = int(width), int(height)
        self.places: list[Place] = []
        self.faces: list[OnFace] = []
        self._transform = _IDENTITY
        self._opacity = 1.0
        self._clip: tuple[float, float, float, float] | None = None
        self._stack: list[tuple] = []
        self._painted = None
        self._brush = (0, 0, 0, 255)

    # The painter's state -------------------------------------------------------------------------------------

    def save(self) -> None:
        self._stack.append((self._transform, self._opacity, self._clip, self._brush))

    def restore(self) -> None:
        if self._stack:
            self._transform, self._opacity, self._clip, self._brush = self._stack.pop()

    def translate(self, dx, dy: float | None = None) -> None:
        if dy is None:  # a QPointF, as QPainter takes it
            dx, dy = dx.x(), dx.y()
        a, b, c, d, e, f = self._transform
        self._transform = (a, b, c, d, a * dx + c * dy + e, b * dx + d * dy + f)

    def rotate(self, degrees: float) -> None:
        a, b, c, d, e, f = self._transform
        r = math.radians(degrees)
        cos, sin = math.cos(r), math.sin(r)
        if degrees % 90 == 0:  # as QTransform: exact for quarter turns
            cos, sin = round(cos), round(sin)
        self._transform = (cos * a + sin * c, cos * b + sin * d, -sin * a + cos * c, -sin * b + cos * d, e, f)

    def scale(self, sx: float, sy: float) -> None:
        a, b, c, d, e, f = self._transform
        self._transform = (a * sx, b * sx, c * sy, d * sy, e, f)

    def _map(self, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = self._transform
        return a * x + c * y + e, b * x + d * y + f

    def opacity(self, value: float | None = None) -> float:
        """As QPainter.setOpacity: this opacity from here on (until restore), not multiplied. With no value, the
        opacity now (as QPainter.opacity())."""
        if value is not None:
            self._opacity = max(0.0, min(1.0, float(value)))
        return self._opacity

    def clip(self, x: float, y: float, w: float, h: float) -> None:
        """Only this box (in the current coordinates, which mustn't be turned) shows of what's drawn next."""
        corners = [self._map(px, py) for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))]
        xs, ys = [p[0] for p in corners], [p[1] for p in corners]
        box = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        if self._clip is not None:
            box = _intersect(self._clip, box)
        self._clip = box

    # Drawing -------------------------------------------------------------------------------------------------

    def image(self, key: str, image, x: float, y: float, w: float, h: float,
              src: tuple[float, float, float, float] | None = None) -> None:
        if image is None or w <= 0 or h <= 0 or self._opacity <= 0.0:
            return
        where = self._transform
        a, b, c, d, e, f = where
        if a * d - b * c < 0:  # drawn mirrored (scale(-1, 1)): the engine only turns, so the picture itself is flipped
            image, key = flipped(image), f"{key}/flipped"
            x, where = -(x + w), (-a, -b, c, d, e, f)
            if src is not None:
                src = (image.width() - src[0] - src[2], src[1], src[2], src[3])
        self.places.append(Place(key, image, float(x), float(y), float(w), float(h), src, where,
                                 self._opacity, self._clip))
        self._painted = None

    def fill(self, rgba: tuple[int, int, int, int], x: float, y: float, w: float, h: float) -> None:
        r, g, b, a = (int(v) for v in rgba)
        self.image(f"fill:{r},{g},{b},{a}", solid((r, g, b, a)), x, y, w, h, (1, 1, 2, 2))

    # On faces -------------------------------------------------------------------------------------------------

    def face_paint(self, key: str, image, face: dict, points, opacity: float = 1.0, light: float = 0.4) -> None:
        """`image` (a QImage, drawn on the flat face map: 1024 x 1024 is plenty) stretched over the face: `points` is
        its 468 (x, y, z) in the current coordinates (face["mesh"], steadied). `light`: how strongly the paint takes
        the real face's light and shadow (0 flat)."""
        if image is not None:
            self._on_face(1, face, points, opacity, key=key, image=image, light=float(light))

    def face_parts(self, face: dict, points, tint: tuple[float, float, float] = (0, 0, 0), amount: float = 1.0,
                   soft: float = 0.07, opacity: float = 1.0) -> None:
        """The camera's own eyes with their brows, and lips, live, at `points` (which may be moved or made bigger:
        they go along). The skin round them turns to `tint` (0 to 255) by `amount`; `soft`: how wide the edge fades,
        a share of the distance between the eyes. The camera as it comes, before its leaf's colour filters."""
        self._on_face(2, face, points, opacity, soft=float(soft), amount=float(amount),
                      tint=tuple(max(0.0, min(1.0, float(v) / 255.0)) for v in tint[:3]))

    def face_beauty(self, face: dict, points, smooth: float = 0.0, eyes: float = 0.0, under: float = 0.0,
                    glow: float = 0.0, opacity: float = 1.0, moved=None) -> None:
        """The camera's own face touched up, live, over itself, each 0 to 1: `smooth` the skin (a beard, eyes, brows
        and lips stay; the finest grain does too), clearer `eyes`, less shadow `under` them, and a `glow` on the high
        points. The skin keeps its own colour. The camera as it comes, before its leaf's colour filters.
        `moved` (while WARP): the face reshaped too, as face_warp does, in the same go."""
        smooth, eyes, under, glow = (max(0.0, min(1.0, float(v))) for v in (smooth, eyes, under, glow))
        if moved is not None and WARP:
            self._on_face(5, face, moved, opacity, came_from=points, soft=smooth, tint=(eyes, under, glow))
        elif BEAUTY and (smooth or eyes or under or glow):
            self._on_face(4, face, points, opacity, soft=smooth, tint=(eyes, under, glow))

    def face_warp(self, face: dict, points, moved, opacity: float = 1.0) -> None:
        """The camera's own face reshaped, live: each of the 468 `points` drawn at its place in `moved` (bigger eyes,
        a tiny face). The picture round the face, about half its size out, stretches to join up. Give face_paint the
        moved points and it follows."""
        self.face_beauty(face, points, opacity=opacity, moved=moved)

    def hide_person(self, face: dict, opacity: float = 1.0) -> None:
        """Everyone on the face's camera leaf covered with the room behind them, on what's drawn below this source."""
        leaf = face.get("leaf")
        if leaf is None or len(leaf) != 4:
            return
        self._on_face(3, face, [(x * self.width, y * self.height, 0.0) for x, y in leaf], opacity)

    def _on_face(self, kind: int, face: dict, points, opacity: float, **more) -> None:
        opacity = max(0.0, min(1.0, float(opacity) * self._opacity))
        camera, canvas = face.get("source"), face.get("canvas")
        if not FACES or not camera or not canvas or opacity <= 0.0:
            return
        spots = np.array(points, np.float32)
        seen = None
        if kind != 3:
            mesh = (face.get("local") or {}).get("mesh")
            seen = np.asarray(() if mesh is None else mesh, np.float32)
            if spots.shape != (FACE_POINTS, 3) or seen.shape != (FACE_POINTS, 3):
                return
            seen = seen[:, :2]
            a, b, c, d, e, f = self._transform
            x, y = spots[:, 0].copy(), spots[:, 1].copy()
            spots[:, 0], spots[:, 1] = a * x + c * y + e, b * x + d * y + f
            if kind == 5:
                was = np.array(more["came_from"], np.float32)
                if was.shape != (FACE_POINTS, 3) or not np.isfinite(was).all():
                    return
                x, y = was[:, 0], was[:, 1]
                more["came_from"] = np.column_stack([a * x + c * y + e, b * x + d * y + f])
        if not np.isfinite(spots).all():
            return
        self.faces.append(OnFace(kind, len(self.places), str(camera), str(canvas), spots, seen,
                                 float(face.get("skin") or 0.0), opacity, **more))

    # QPainter's names, so a plugin's paint() can draw into a Drawn as it painted into a QImage -----------------

    def setRenderHint(self, *_args) -> None:  # noqa: N802 (QPainter's name)
        pass

    def end(self) -> None:
        pass

    def setOpacity(self, value: float) -> None:  # noqa: N802
        self.opacity(value)

    def setClipRect(self, rect) -> None:  # noqa: N802
        self.clip(rect.x(), rect.y(), rect.width(), rect.height())

    def drawImage(self, target, image, source=None) -> None:  # noqa: N802
        """target: a QRectF, or a QPointF (the picture at its own size); source: the part of it (QRectF)."""
        if hasattr(target, "width"):
            x, y, w, h = target.x(), target.y(), target.width(), target.height()
        else:
            x, y, w, h = target.x(), target.y(), image.width(), image.height()
        src = (source.x(), source.y(), source.width(), source.height()) if source is not None else None
        self.image(f"art:{image.cacheKey()}", image, x, y, w, h, src)

    def fillRect(self, rect, color) -> None:  # noqa: N802
        self.fill(color.getRgb(), rect.x(), rect.y(), rect.width(), rect.height())

    def setPen(self, *_args) -> None:  # noqa: N802 (outlines aren't drawn: discs and boxes only)
        pass

    def setBrush(self, color) -> None:  # noqa: N802
        self._brush = tuple(int(v) for v in color.getRgb())

    def drawEllipse(self, centre, rx: float, ry: float) -> None:  # noqa: N802
        """A disc of the brush's colour (QPainter.drawEllipse(QPointF, rx, ry))."""
        image = disc(self._brush)
        self.image(f"disc:{self._brush}", image, centre.x() - rx, centre.y() - ry, 2 * rx, 2 * ry)

    # For Python's compositor -----------------------------------------------------------------------------------

    def paint(self):
        """The list painted with a QPainter (a QImage, premultiplied ARGB)."""
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QImage, QPainter, QTransform

        image = QImage(max(1, self.width), max(1, self.height), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for place in self.places:
            p.save()
            if place.clip is not None:
                p.setClipRect(QRectF(*place.clip))
            p.setTransform(QTransform(*place.transform))
            p.setOpacity(place.opacity)
            src = QRectF(*place.src) if place.src else QRectF(QPointF(0, 0), QPointF(place.image.width(),
                                                                                       place.image.height()))
            p.drawImage(QRectF(place.x, place.y, place.w, place.h), place.image, src)
            p.restore()
        p.end()
        return image

    def picture(self) -> np.ndarray:
        """paint() as a pBGRA frame (core/painted.Frame), painted once."""
        if self._painted is None:
            from sprigcast.core.painted import Frame

            self._painted = Frame()(self.paint())
        return self._painted

    @property
    def nbytes(self) -> int:
        return self.width * self.height * 4

    # For the engine ----------------------------------------------------------------------------------------------

    def items(self) -> list[tuple[str, object, float, float, float, float, float, tuple[int, int, int, int], float]]:
        """Each picture as the engine draws it: (key, image, x, y (its box's top left, unturned), width, height,
        rotation in degrees about its middle, crop (left, top, right, bottom pixels of the picture), opacity).
        Pictures clipped away entirely are left out (`shown`: how many are in before each place)."""
        out = []
        self.shown = shown = []
        for place in self.places:
            shown.append(len(out))
            iw, ih = place.image.width(), place.image.height()
            sx, sy, sw, sh = place.src if place.src else (0.0, 0.0, float(iw), float(ih))
            a, b, c, d, e, f = place.transform
            ax, ay = a * place.w, b * place.w  # the box's top edge and left edge, mapped
            dx, dy = c * place.h, d * place.h
            width, height = math.hypot(ax, ay), math.hypot(dx, dy)
            if width <= 1e-6 or height <= 1e-6 or sw <= 0 or sh <= 0:
                continue
            mx, my = place.x + place.w / 2, place.y + place.h / 2
            middle_x, middle_y = a * mx + c * my + e, b * mx + d * my + f
            rotation = math.degrees(math.atan2(ay, ax)) if ay else (0.0 if ax > 0 else 180.0)
            crop = [sx, sy, iw - sx - sw, ih - sy - sh]
            x, y = middle_x - width / 2, middle_y - height / 2
            if place.clip is not None:
                if abs(rotation) > 3.0:
                    pass  # turned well over: not clipped (the plugins clip only upright or barely wobbling pictures)
                else:
                    kept = _intersect(place.clip, (x, y, width, height))
                    if kept[2] <= 0 or kept[3] <= 0:
                        continue
                    per_x, per_y = sw / width, sh / height  # picture pixels per box unit
                    crop[0] += (kept[0] - x) * per_x
                    crop[1] += (kept[1] - y) * per_y
                    crop[2] += (x + width - kept[0] - kept[2]) * per_x
                    crop[3] += (y + height - kept[1] - kept[3]) * per_y
                    x, y, width, height = kept
            whole = [max(0, round(c)) for c in crop]
            if iw - whole[0] - whole[2] <= 0 or ih - whole[1] - whole[3] <= 0:
                continue
            out.append((place.key, place.image, x, y, width, height, rotation, tuple(whole), place.opacity))
        shown.append(len(out))
        return out


class Marquee(Drawn):
    """A Drawn whose places from `moving_from` on slide left on their own: px_per_s box units a second from t0
    (time.perf_counter()), repeating every `period` units (0: once), shown only between clip_x0 and clip_x1. The
    engine slides it itself (Engine.source_marquee): a source hands one over when its words or look change, not
    every frame (Hemlock idea 2, user 2026-12-10: News ticker first). Moving places are upright and unclipped;
    the engine crops them at the clip edges."""

    def __init__(self, width: int, height: int):
        super().__init__(width, height)
        self.moving_from = 0
        self.px_per_s = 0.0
        self.clip_x0, self.clip_x1 = 0.0, float(width)
        self.period = 0.0
        self.t0 = 0.0

    def start_sliding(self, px_per_s: float, clip_x0: float, clip_x1: float, period: float, t0: float) -> None:
        """Places added from here on slide."""
        self.moving_from = len(self.places)
        self.px_per_s, self.clip_x0, self.clip_x1, self.period, self.t0 = (
            float(px_per_s), float(clip_x0), float(clip_x1), float(period), float(t0))

    def at(self, now: float) -> Drawn:
        """The same picture as a plain list at `now` (Python's compositor, tests): where the engine draws it."""
        out = Drawn(self.width, self.height)
        out.places = self.places[: self.moving_from]
        moved = self.px_per_s * max(0.0, now - self.t0)
        if self.period > 0:
            moved %= self.period
        clip = (self.clip_x0, 0.0, self.clip_x1 - self.clip_x0, float(self.height))
        for place in self.places[self.moving_from:]:
            x = place.x - moved
            copies = [x]
            if self.period > 0:
                while x - self.period + place.w > self.clip_x0:
                    x -= self.period
                    copies.append(x)
                x = place.x - moved
                while x + self.period < self.clip_x1:
                    x += self.period
                    copies.append(x)
            for cx in copies:
                out.places.append(Place(place.key, place.image, cx, place.y, place.w, place.h, place.src,
                                        place.transform, place.opacity, clip))
        return out

    def picture(self) -> np.ndarray:
        """Painted where it is now (never kept: it moves)."""
        import time

        return self.at(time.perf_counter()).picture()


def _intersect(a, b) -> tuple[float, float, float, float]:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0))
