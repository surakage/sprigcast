"""Acorn Toss's specials: short scenes starring the Village Critters, each with its own sound, that a viewer sets off
from the Twitch extension (Bits by default; user 2026-12-23 "premium ones like sounds and others", our own take on
Viewer Attack's special attacks). Plus the Golden Acorn, the prize of the Bits goal.

    Owl Swoop         Eclipsowl swoops down through the spot the viewer tapped and away, dropping a feather or two
    Bee Swarm         a cloud of Pollipuffs buzzes about the spot, then drifts off
    Peck Peck         Wayfinch lands on the spot and pecks cracks into the screen
    Stink Cloud       a green cloud rolls up from the bottom of the screen and slowly clears
    Big Bark          Bellowhound jumps up huge from the bottom and barks (a jumpscare)
    Critter Stampede  a herd of critters runs across the bottom of the screen
    Chimeling Says    Chimeling flies in with the viewer's message in a bubble (read out by Text to Speech if it's on)

the scares and memes in acorn_pranks (Ghost Scare, Bat Swarm, ... Cool Shades, Air Horn, Sad Trombone), and the screen
shows in acorn_weather (Rain Shower, Thunderstorm, Fireworks, Blizzard, ...).

The critters are their Critter Catch stage films (critter_stage); everything else is painted once and kept. Every
sound is made here from nothing (no recordings, nothing anyone owns). Nothing runs while no special is on.
"""

from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from sprigcast import acorn_pranks, acorn_trouble, acorn_weather

# id, name, star critter ("" none), seconds, Bits it starts at, what it does (the settings' tips)
SPECIALS = (
    ("owl", "Owl Swoop", "eclipsowl", 3.4, 100, "Eclipsowl swoops through the spot and away"),
    ("bees", "Bee Swarm", "pollipuff", 5.5, 100, "Pollipuffs buzz about the spot"),
    ("peck", "Peck Peck", "wayfinch", 5.0, 50, "Wayfinch pecks cracks into the screen"),
    ("stink", "Stink Cloud", "", 6.0, 100, "A green cloud rolls up and slowly clears"),
    ("bark", "Big Bark", "bellowhound", 2.6, 250, "Bellowhound jumps up huge and barks"),
    ("stampede", "Critter Stampede", "", 5.5, 250, "A herd of critters runs across the bottom"),
    ("chime", "Chimeling Says", "chimeling", 8.0, 100, "Chimeling brings the viewer's message"),
    *acorn_pranks.SCARES,
    *acorn_pranks.MEMES,
    *acorn_weather.SHOWS,
    *acorn_trouble.ALL,
)
GROUP = {s[0]: acorn_pranks.GROUP.get(s[0]) or acorn_weather.GROUP.get(s[0]) or acorn_trouble.GROUP.get(s[0], "special")
         for s in SPECIALS}  # special, scare, meme, show, sound, trouble or mess
IDS = tuple(s[0] for s in SPECIALS)
NAMES = {s[0]: s[1] for s in SPECIALS}
SECONDS = {s[0]: s[3] for s in SPECIALS}
STAR = {s[0]: s[2] for s in SPECIALS}
FILM_FPS = 24
NOTE_MOST = 100
HERD = ("cinderpup", "crumbun", "pilfurr", "burrbit", "pinecub", "drizzlet", "loafhare", "cobbletort", "keykit",
        "summitgoat", "bramblet", "puffpaw")
_PAINTED: dict[str, Any] = {}


@dataclass
class Special:
    kind: str
    x: float  # the spot the viewer tapped, 0 to 1 of the canvas
    y: float
    born: float
    name: str = ""
    note: str = ""
    seed: int = 0
    heard: set = field(default_factory=set)
    herd: tuple = ()
    films: dict = field(default_factory=dict)  # name -> its critter_stage.Film, held while this plays
    size: float = 1.0  # a meme's size (Meme Size)
    track: dict = field(default_factory=dict)  # a meme following the streamer's face (acorn_pranks.spot)
    lasts: float = 0.0  # its own length (a mess: until its time is up or it is wiped); 0: the kind's

    @property
    def seconds(self) -> float:
        return self.lasts or SECONDS.get(self.kind, 3.0)


def make(kind: str, x: float, y: float, now: float, name: str = "", note: str = "", size: float = 1.0) -> Special:
    rnd = random.Random()
    seed = rnd.randrange(1 << 30)
    herd = tuple(random.Random(seed).sample(HERD, 7)) if kind == "stampede" else ()
    sp = Special(kind, min(1.0, max(0.0, x)), min(1.0, max(0.0, y)), now, name, note[:NOTE_MOST], seed, herd=herd,
                 size=size)
    warm(sp)
    return sp


def warm(sp: Special) -> None:
    """Starts reading the films it needs (on the UI thread, so the first pictures are there when it plays)."""
    from sprigcast import critter_stage

    for name in (STAR.get(sp.kind) and (STAR[sp.kind],)) or sp.herd:
        sp.films[name] = critter_stage.film(name)  # held here: the stage's own few kept films may move on


def alive(sp: Special, now: float) -> bool:
    return now - sp.born < sp.seconds


# Drawing (the stage films face right; flip turns one to face left) -----------------------------------------------------------------------------------------------------------


def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _critter(d, sp: Special, name: str, action: str, i: int, x: float, y: float, tall: float, flip: bool = False,
             opacity: float = 1.0, turn: float = 0.0) -> bool:
    """A critter's film picture with its feet at (x, y), `tall` pixels tall (its film the one this special holds)."""
    from sprigcast import critter_stage

    film = sp.films.get(name)
    known = critter_stage.info(name)
    if film is None or known is None:
        return False
    count = film.count(action) if action in film.first else 0
    if not count:
        return False
    found = film.at(action, i % count)
    if found is None:
        return False
    image, left, top = found
    scale = tall / max(1.0, float(known.get("tall") or 180))
    d.save()
    d.translate(x, y)
    if turn:
        d.rotate(turn)
    if flip:
        d.scale(-1, 1)
    d.opacity(opacity)
    d.image(f"stage:{name}:{action}:{i % count}", image, left * scale, top * scale, image.width() * scale,
            image.height() * scale)
    d.restore()
    return True


def draw(d, sp: Special, now: float, w: int, h: int) -> None:
    t = now - sp.born
    if t < 0:
        return
    how = getattr(_Draw, sp.kind, None) or acorn_pranks.DRAW.get(sp.kind) or acorn_weather.DRAW.get(sp.kind) \
        or acorn_trouble.DRAW.get(sp.kind) or _Draw.owl
    how(d, sp, t, w, h)


class _Draw:
    @staticmethod
    def owl(d, sp: Special, t: float, w: int, h: int) -> None:
        share = t / sp.seconds
        left = sp.seed % 2 == 0
        sx, ex = (-0.15 * w, 1.15 * w) if left else (1.15 * w, -0.15 * w)
        x = sx + (ex - sx) * share
        dip = sp.y * h
        y = -0.12 * h + (dip + 0.12 * h) * (1 - (2 * share - 1) ** 2)  # down through the spot and back up
        tall = 0.36 * h
        _critter(d, sp, "eclipsowl", "run", int(t * FILM_FPS), x, y + tall * 0.45, tall, flip=not left,
                 turn=(-14 if left else 14) * (2 * share - 1))
        rnd = random.Random(sp.seed)
        for n in range(3):  # feathers left where it passed, rocking down
            born = 0.5 + n * 0.08
            if share > born:
                age = (share - born) * sp.seconds
                fx = sp.x * w + rnd.uniform(-60, 60) + math.sin(age * 3 + n) * 30
                fy = dip + rnd.uniform(-20, 20) + age * 90
                d.save()
                d.translate(fx, fy)
                d.rotate(math.sin(age * 3 + n) * 35)
                d.opacity(max(0.0, 1 - age / 2.2))
                img = _feather()
                d.image("special:feather", img, -18, -40, 36, 80)
                d.restore()

    @staticmethod
    def bees(d, sp: Special, t: float, w: int, h: int) -> None:
        rnd = random.Random(sp.seed)
        cx, cy = sp.x * w, sp.y * h
        come, go = 0.9, sp.seconds - 1.0
        for n in range(12):
            a0, r0, sp0 = rnd.uniform(0, math.tau), rnd.uniform(60, 190), rnd.uniform(2.2, 3.6) * rnd.choice((-1, 1))
            lag = rnd.uniform(0, 0.4)
            ang = a0 + sp0 * t
            bx, by = cx + math.cos(ang) * r0, cy + math.sin(ang * 1.3) * r0 * 0.55 + math.sin(t * 9 + n) * 8
            if t < come + lag:  # in from the right edge
                e = _ease((t) / (come + lag))
                bx, by = w * 1.1 + (bx - w * 1.1) * e, cy - 80 + (by - cy + 80) * e
            elif t > go + lag:  # off to the left
                e = _ease((t - go - lag) / 1.0)
                bx, by = bx + (-w * 0.2 - bx) * e, by - 120 * e
            _critter(d, sp, "pollipuff", "flail", int(t * FILM_FPS) + n * 3, bx, by, 0.1 * h,
                     flip=math.cos(ang) * sp0 > 0)  # facing the way it goes round

    @staticmethod
    def peck(d, sp: Special, t: float, w: int, h: int) -> None:
        cx, cy = sp.x * w, sp.y * h
        tall = 0.16 * h
        land, leave = 0.8, sp.seconds - 1.0
        pecks = max(0, min(5, int((t - land) / 0.42) + 1)) if t >= land else 0
        fade = 1.0 if t < leave else max(0.0, 1 - (t - leave) / 1.0)
        if pecks:
            img = _cracks(min(5, pecks))
            side = 180 + 74 * pecks
            d.save()
            d.opacity(fade)
            d.image(f"special:cracks:{min(5, pecks)}", img, cx - side / 2, cy - side / 2, side, side)
            d.restore()
        if t < land:  # flies in from the top corner
            e = _ease(t / land)
            x, y = cx + (1 - e) * 0.5 * w, cy - (1 - e) * 0.6 * h
            _critter(d, sp, "wayfinch", "run", int(t * FILM_FPS), x + 20, y + tall * 0.9, tall, flip=True)
        elif t < leave:
            i = int((t - land) * FILM_FPS * 1.6)
            _critter(d, sp, "wayfinch", "call", i, cx + tall * 0.55, cy + tall * 0.85, tall, flip=True)
        else:
            e = _ease(t - leave)
            _critter(d, sp, "wayfinch", "run", int(t * FILM_FPS), cx + tall * 0.55 - e * 0.5 * w, cy + tall * 0.85 - e * 0.6 * h,
                     tall, flip=True)

    @staticmethod
    def stink(d, sp: Special, t: float, w: int, h: int) -> None:
        rnd = random.Random(sp.seed)
        rise = _ease(t / 1.4)
        clear = max(0.0, (t - (sp.seconds - 2.2)) / 2.2)
        for n in range(16):
            px, size = rnd.uniform(-0.05, 1.05) * w, rnd.uniform(0.28, 0.5) * h
            top = h * (1.05 - rnd.uniform(0.35, 0.85) * rise) + math.sin(t * 1.3 + n) * 14
            d.save()
            d.translate(px + math.sin(t * 0.8 + n) * 24, top)
            d.opacity(max(0.0, 0.85 - clear) * min(1.0, t * 2))
            d.image(f"special:puff:{n % 3}", _puff(n % 3), -size / 2, -size / 2, size, size)
            d.restore()
        for n in range(5):  # wavy stink lines
            d.save()
            d.translate(rnd.uniform(0.15, 0.85) * w, h * (0.75 - 0.35 * rise) - (t * 40 + n * 30) % 160)
            d.opacity(max(0.0, 0.9 - clear) * (0.6 + 0.4 * math.sin(t * 4 + n)))
            d.image("special:wiggle", _wiggle(), -22, -70, 44, 140)
            d.restore()

    @staticmethod
    def bark(d, sp: Special, t: float, w: int, h: int) -> None:
        up = 0.25
        rise = _ease(t / up)
        sink = _ease((t - (sp.seconds - 0.5)) / 0.5) if t > sp.seconds - 0.5 else 0.0
        tall = 0.95 * h
        shake = math.sin(t * 80) * 12 if up < t < sp.seconds - 0.5 else 0.0
        y = h + tall * 0.95 - (tall * 0.98) * rise + tall * sink
        _critter(d, sp, "bellowhound", "alarm", int(t * FILM_FPS), w / 2 + shake, y, tall)

    @staticmethod
    def stampede(d, sp: Special, t: float, w: int, h: int) -> None:
        rnd = random.Random(sp.seed)
        for n, name in enumerate(sp.herd):
            start = n * 0.42 + rnd.uniform(0, 0.25)
            speed = w * rnd.uniform(0.42, 0.55)
            x = -0.12 * w + (t - start) * speed
            if x < -0.2 * w or x > 1.2 * w:
                continue
            tall = rnd.uniform(0.19, 0.27) * h
            y = h * rnd.uniform(0.86, 0.97) - abs(math.sin((t - start) * 9)) * 14
            _critter(d, sp, name, "run", int(t * FILM_FPS) + n * 5, x, y, tall)  # (films face right)

    @staticmethod
    def chime(d, sp: Special, t: float, w: int, h: int) -> None:
        tall = 0.22 * h
        sx, sy = min(0.8 * w, max(0.2 * w, sp.x * w)), min(0.85 * h, max(0.5 * h, sp.y * h))  # room above for the bubble
        arrive, leave = 0.9, sp.seconds - 0.9
        if t < arrive:
            e = _ease(t / arrive)
            _critter(d, sp, "chimeling", "run", int(t * FILM_FPS), -0.1 * w + (sx + 0.1 * w) * e,
                     sy - (1 - e) * 0.3 * h, tall)
            return
        if t > leave:
            e = _ease((t - leave) / 0.9)
            _critter(d, sp, "chimeling", "run", int(t * FILM_FPS), sx + e * 0.7 * w, sy - e * 0.4 * h, tall)
            return
        _critter(d, sp, "chimeling", "idle", int((t - arrive) * FILM_FPS), sx, sy, tall)
        bubble = _bubble(sp.name, sp.note)
        bw, bh = bubble.width(), bubble.height()
        pop = _ease((t - arrive) / 0.25)
        d.save()
        d.translate(sx + tall * 0.35, sy - tall * 1.05)
        d.scale(pop * 1.35, pop * 1.35)
        d.image(f"special:bubble:{sp.seed}", bubble, 0, -bh, bw, bh)
        d.restore()


def golden_art(kind: str, px: int):
    """The Golden Acorn (the acorn's own picture in gold, with a shine) or its splat."""
    key = f"golden:{kind}:{px}"
    if key in _PAINTED:
        return _PAINTED[key]
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

    base = QImage(str(_art("acorn" if kind == "item" else "acorn-splat-0")))
    if base.isNull():
        base = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        base.fill(0)
    base = base.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    image = _gilded(base.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied))
    p = QPainter(image)
    try:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        glow = QRadialGradient(QPointF(px * 0.38, px * 0.32), px * 0.5)
        glow.setColorAt(0, QColor(255, 246, 190, 140))
        glow.setColorAt(1, QColor(255, 210, 80, 0))
        p.fillRect(image.rect(), glow)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(QRectF(0, 0, px, px), base)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        rnd = random.Random(px)
        for _ in range(7 if kind == "item" else 12):  # sparkles
            x, y, s = rnd.uniform(0.1, 0.9) * px, rnd.uniform(0.1, 0.9) * px, rnd.uniform(0.03, 0.07) * px
            p.setBrush(QColor(255, 255, 235, 235))
            p.drawPolygon([QPointF(x, y - s), QPointF(x + s * 0.25, y - s * 0.25), QPointF(x + s, y),
                           QPointF(x + s * 0.25, y + s * 0.25), QPointF(x, y + s), QPointF(x - s * 0.25, y + s * 0.25),
                           QPointF(x - s, y), QPointF(x - s * 0.25, y - s * 0.25)])
    finally:
        p.end()
    _PAINTED[key] = image
    return image


def _gilded(image):
    """The picture in gold: its light and shade kept, its colours turned to a gold ramp (the ink lines stay dark)."""
    from PySide6.QtGui import QImage

    w, h = image.width(), image.height()
    ptr = image.constBits()
    a = np.frombuffer(ptr, np.uint8, count=image.bytesPerLine() * h).reshape(h, image.bytesPerLine())[:, :w * 4]
    a = a.reshape(h, w, 4).astype(np.float32)
    alpha = a[..., 3:4] / 255.0
    rgb = np.where(alpha > 0, a[..., :3] / np.maximum(alpha, 1e-3), 0)  # un-premultiplied B, G, R
    lum = (0.11 * rgb[..., 0] + 0.59 * rgb[..., 1] + 0.3 * rgb[..., 2]) / 255.0
    lum = np.clip((lum - 0.06) * 1.35, 0, 1)[..., None]
    dark, mid, light = np.array([20, 70, 140.0]), np.array([30, 180, 245.0]), np.array([200, 245, 255.0])  # BGR
    gold = np.where(lum < 0.6, dark + (mid - dark) * (lum / 0.6), mid + (light - mid) * ((lum - 0.6) / 0.4))
    out = np.empty((h, w, 4), np.uint8)
    out[..., :3] = np.clip(gold * alpha, 0, 255)
    out[..., 3] = a[..., 3]
    made = QImage(out.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied)
    return made.copy()


def _art(name: str):
    from pathlib import Path

    here = Path(__file__).resolve().parent / "store" / "assets" / "acorn_toss" / f"{name}.webp"
    if here.exists():
        return here
    from sprigcast import plugin_store

    return plugin_store.STORE_DIR / "assets" / "acorn_toss" / f"{name}.webp"


def _canvas(w: int, h: int):
    from PySide6.QtGui import QImage, QPainter

    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return image, p


INK = "#2b1d12"


def _feather():
    if "feather" not in _PAINTED:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPainterPath, QPen

        image, p = _canvas(72, 160)
        path = QPainterPath(QPointF(36, 8))
        path.cubicTo(QPointF(70, 50), QPointF(60, 120), QPointF(36, 152))
        path.cubicTo(QPointF(12, 120), QPointF(2, 50), QPointF(36, 8))
        p.setPen(QPen(QColor(INK), 4))
        p.setBrush(QColor("#3c4a8a"))
        p.drawPath(path)
        p.setPen(QPen(QColor("#d6dcff"), 3))
        p.drawLine(QPointF(36, 20), QPointF(36, 150))
        p.end()
        _PAINTED["feather"] = image
    return _PAINTED["feather"]


def _cracks(stage: int):
    key = f"cracks:{stage}"
    if key not in _PAINTED:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPen

        image, p = _canvas(512, 512)
        rnd = random.Random(11)
        c = QPointF(256, 256)
        for arm in range(4 + stage * 2):
            ang = arm * math.tau / (4 + stage * 2) + rnd.uniform(-0.3, 0.3)
            pts, at = [c], c
            for _ in range(2 + stage):
                ang += rnd.uniform(-0.5, 0.5)
                step = rnd.uniform(24, 44)
                at = QPointF(at.x() + math.cos(ang) * step, at.y() + math.sin(ang) * step)
                pts.append(at)
            for width, colour in ((14, QColor(255, 255, 255, 170)), (6, QColor(INK))):
                p.setPen(QPen(colour, width))
                for a, b in itertools.pairwise(pts):
                    p.drawLine(a, b)
        p.setPen(QPen(QColor(INK), 4))
        p.setBrush(QColor(255, 255, 255, 90))
        p.drawEllipse(c, 16 + stage * 3, 16 + stage * 3)
        p.end()
        _PAINTED[key] = image
    return _PAINTED[key]


def _puff(n: int):
    key = f"puff:{n}"
    if key not in _PAINTED:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPen, QRadialGradient

        image, p = _canvas(256, 256)
        rnd = random.Random(n + 3)
        blobs = [(128 + rnd.uniform(-50, 50), 128 + rnd.uniform(-40, 40), rnd.uniform(46, 72)) for _ in range(6)]
        p.setPen(QPen(QColor("#3d5a1e"), 6))
        p.setBrush(QColor("#7fae3a"))
        for x, y, r in blobs:
            p.drawEllipse(QPointF(x, y), r, r)
        p.setPen(QPen(QColor(0, 0, 0, 0), 0))
        for x, y, r in blobs:  # inside, the outlines between blobs go: one cloud
            glow = QRadialGradient(QPointF(x - r * 0.3, y - r * 0.35), r)
            glow.setColorAt(0, QColor("#c3e07a"))
            glow.setColorAt(1, QColor("#7fae3a"))
            p.setBrush(glow)
            p.drawEllipse(QPointF(x, y), r - 3, r - 3)
        p.end()
        _PAINTED[key] = image
    return _PAINTED[key]


def _wiggle():
    if "wiggle" not in _PAINTED:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPainterPath, QPen

        image, p = _canvas(88, 280)
        path = QPainterPath(QPointF(44, 270))
        for k in range(6):
            y = 270 - (k + 1) * 42
            path.quadTo(QPointF(44 + (30 if k % 2 else -30), y + 21), QPointF(44, y))
        p.setBrush(QColor(0, 0, 0, 0))
        p.setPen(QPen(QColor("#3d5a1e"), 12))
        p.drawPath(path)
        p.setPen(QPen(QColor("#b7d86a"), 6))
        p.drawPath(path)
        p.end()
        _PAINTED["wiggle"] = image
    return _PAINTED["wiggle"]


def _bubble(name: str, note: str):
    key = f"bubble:{name}:{note}"
    if key in _PAINTED:
        return _PAINTED[key]
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainterPath, QPen

    width = 520
    body = QFont("Nunito")
    body.setPixelSize(30)
    body.setWeight(QFont.Weight.Bold)
    head = QFont("Nunito")
    head.setPixelSize(24)
    head.setWeight(QFont.Weight.Black)
    text = note or "Hi!"
    box = QFontMetricsF(body).boundingRect(QRectF(0, 0, width - 56, 2000), int(Qt.TextFlag.TextWordWrap), text)
    high = int(box.height() + 98)
    image, p = _canvas(width, high + 34)
    path = QPainterPath()
    path.addRoundedRect(QRectF(4, 4, width - 8, high - 8), 28, 28)
    tail = QPainterPath(QPointF(40, high - 12))
    tail.lineTo(QPointF(18, high + 28))
    tail.lineTo(QPointF(84, high - 12))
    path = path.united(tail)
    p.setPen(QPen(QColor(INK), 5))
    p.setBrush(QColor("#fffaf0"))
    p.drawPath(path)
    p.setFont(head)
    p.setPen(QColor("#a2621f"))
    p.drawText(QRectF(28, 18, width - 56, 30), int(Qt.AlignmentFlag.AlignLeft), f"{name or 'Someone'} says")
    p.setFont(body)
    p.setPen(QColor(INK))
    p.drawText(QRectF(28, 54, width - 56, box.height() + 8), int(Qt.TextFlag.TextWordWrap), text)
    p.end()
    if len(_PAINTED) > 60:
        for old in [k for k in _PAINTED if k.startswith("bubble:")][:20]:
            del _PAINTED[old]
    _PAINTED[key] = image
    return image


# Sound: when each sound starts in a special, and the sounds, made once ------------------------------------------

CUES = {"owl": ((0.5, "hoot"), (1.5, "hoot")), "bees": ((0.0, "buzz"),),
        "peck": ((0.8, "peck"), (1.22, "peck"), (1.64, "peck"), (2.06, "peck"), (2.48, "crack")),
        "stink": ((0.0, "pfft"),), "bark": ((0.18, "bark"), (0.95, "bark")), "stampede": ((0.0, "rumble"),),
        "chime": ((0.6, "chime"),), "golden": ((0.0, "sparkle"),), **acorn_pranks.CUES,
        **acorn_weather.CUES, **acorn_trouble.CUES}
_SFX: dict[str, np.ndarray] = {}
BEDS = {"buzz", "rumble", "flaps", "hum", "whisper"}  # long sounds under the rest: a little under the top


def sfx(name: str) -> np.ndarray:
    if name in _SFX:
        return _SFX[name]
    from sprigcast.sources.audio import SAMPLE_RATE as R

    rnd = np.random.default_rng(len(name) * 31 + 5)

    def env(n: int, attack: float, release: float) -> np.ndarray:
        t = np.arange(n, dtype=np.float32) / R
        return np.minimum(1.0, t / max(1e-3, attack)) * np.exp(-np.maximum(0.0, t - attack) / max(1e-3, release))

    def smooth(x: np.ndarray, k: int) -> np.ndarray:
        return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same").astype(np.float32)

    if name == "hoot":  # a soft owl's hoo-hoo: a low whistle that slides down a little, then a second shorter one
        out = []
        for length, f0 in ((0.32, 420.0), (0.42, 400.0)):
            n = int(R * length)
            t = np.arange(n, dtype=np.float32) / R
            f = f0 * (1 - 0.12 * t / length) * (1 + 0.012 * np.sin(2 * np.pi * 6 * t))
            phase = 2 * np.pi * np.cumsum(f) / R
            tone = np.sin(phase) + 0.25 * np.sin(2 * phase)
            out += [tone * np.sin(np.pi * t / length) ** 1.5 * 0.42, np.zeros(int(R * 0.07), np.float32)]
        mono = np.concatenate(out)
    elif name == "buzz":  # a swarm: several buzzing wings slightly out of tune, swelling and fading
        n = int(R * 5.2)
        t = np.arange(n, dtype=np.float32) / R
        mono = np.zeros(n, np.float32)
        for k in range(5):
            f = 190 + k * 23 + 14 * np.sin(2 * np.pi * (0.7 + k * 0.3) * t + k)
            phase = 2 * np.pi * np.cumsum(f) / R
            mono += ((phase / np.pi) % 2 - 1).astype(np.float32) * 0.05
        mono = smooth(mono, 5) * np.minimum(1, t / 0.8) * np.minimum(1, (5.2 - t) / 1.2)
    elif name == "peck":  # a hard little tap on glass
        n = int(R * 0.09)
        t = np.arange(n, dtype=np.float32) / R
        mono = (np.sin(2 * np.pi * 2600 * t) * 0.5 + rnd.standard_normal(n) * 0.35) * np.exp(-t * 70)
    elif name == "crack":  # glass giving way: a few sharp ticks running together
        n = int(R * 0.5)
        mono = np.zeros(n, np.float32)
        for k in range(14):
            at = int(R * (0.012 * k + rnd.uniform(0, 0.01)))
            m = int(R * 0.03)
            tt = np.arange(m, dtype=np.float32) / R
            tick = rnd.standard_normal(m).astype(np.float32) * np.exp(-tt * 160) * (0.7 - k * 0.04)
            mono[at:at + m] += tick[:max(0, n - at)]
    elif name == "pfft":  # a long puff and a low rumble under it
        n = int(R * 1.6)
        t = np.arange(n, dtype=np.float32) / R
        hiss = smooth(rnd.standard_normal(n).astype(np.float32), 14) * env(n, 0.05, 0.5) * 0.7
        low = np.sin(2 * np.pi * (70 - 20 * t) * t) * env(n, 0.08, 0.7) * 0.5
        mono = hiss + low
    elif name == "bark":  # a big dog's woof: a falling growl with a rough throat
        n = int(R * 0.38)
        t = np.arange(n, dtype=np.float32) / R
        f = 300 * (1 - 0.45 * t / 0.38)
        phase = 2 * np.pi * np.cumsum(f) / R
        voice = np.sign(np.sin(phase)) * 0.3 + np.sin(phase * 2) * 0.25 + np.sin(phase * 3.02) * 0.15
        voice = smooth(voice.astype(np.float32), 6) + smooth(rnd.standard_normal(n).astype(np.float32), 3) * 0.18
        mono = voice * env(n, 0.012, 0.12) * 1.1
    elif name == "rumble":  # paws on the ground, many and fast, over a low rumble
        n = int(R * 5.0)
        t = np.arange(n, dtype=np.float32) / R
        mono = smooth(rnd.standard_normal(n).astype(np.float32), 80) * 1.4 * np.minimum(1, t / 0.6) * np.minimum(1, (5 - t) / 1.0)
        m = int(R * 0.08)
        tt = np.arange(m, dtype=np.float32) / R
        thump = (np.sin(2 * np.pi * 90 * tt) * np.exp(-tt * 40)).astype(np.float32) * 0.45
        for at in np.arange(0.2, 4.6, 0.11) + rnd.uniform(-0.03, 0.03, len(np.arange(0.2, 4.6, 0.11))):
            i = int(at * R)
            mono[i:i + m] += thump[:max(0, n - i)]
    elif name == "chime":  # wind chimes: a few bell notes, each with its out-of-tune partials
        n = int(R * 2.2)
        mono = np.zeros(n, np.float32)
        for k, f in enumerate((1318.5, 1567.98, 1975.5, 2349.3)):
            at = int(R * 0.14 * k)
            m = n - at
            t = np.arange(m, dtype=np.float32) / R
            bell = sum(np.sin(2 * np.pi * f * r * t) * a for r, a in ((1, 0.5), (2.76, 0.18), (5.4, 0.08)))
            mono[at:] += (bell * np.exp(-t * 2.6) * 0.32).astype(np.float32)
    elif name == "sparkle":  # the Golden Acorn: a quick run of high bell notes going up
        n = int(R * 1.4)
        mono = np.zeros(n, np.float32)
        for k, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0, 2637.0)):
            at = int(R * 0.07 * k)
            t = np.arange(n - at, dtype=np.float32) / R
            mono[at:] += (np.sin(2 * np.pi * f * t) * np.exp(-t * 4.5) * 0.28).astype(np.float32)
    else:
        made = acorn_pranks.sfx(name, R)
        if made is None:
            made = acorn_weather.sfx(name, R)
        if made is None:
            made = acorn_trouble.sfx(name, R)
        mono = made if made is not None else np.zeros(int(R * 0.1), np.float32)
    mono = loud(mono, acorn_weather.PEAKS.get(name) or acorn_trouble.PEAKS.get(name) or (0.7 if name in BEDS else 1.0))
    moving = acorn_trouble.spread(name, mono, R)  # one that goes from ear to ear is kept as it is
    _SFX[name] = both_ears(mono) if moving is None else moving
    return _SFX[name]


def both_ears(mono: np.ndarray) -> np.ndarray:
    """A one-ear sound as the mixer takes it (two columns), kept once: both columns are the same memory."""
    mono = np.ascontiguousarray(mono, np.float32)
    return np.broadcast_to(mono[:, None], (len(mono), 2))


def rest() -> None:
    """Lets go of every picture painted and sound made here, in acorn_pranks and in acorn_weather (made again the next
    time one plays)."""
    _PAINTED.clear()
    _SFX.clear()
    acorn_pranks.rest()
    acorn_weather.rest()
    acorn_trouble.rest()


def loud(mono: np.ndarray, peak: float = 1.0) -> np.ndarray:
    """(user 2026-12-23 "louder sounds") every sound made as loud as it can be without breaking up: its peak at
    `peak`, then a gentle squash so the quiet tail is fuller too."""
    mono = np.asarray(mono, np.float32)
    top = float(np.max(np.abs(mono))) if mono.size else 0.0
    if top < 1e-6:
        return mono
    return (np.tanh(mono / top * 1.6) / np.tanh(1.6) * peak).astype(np.float32)
