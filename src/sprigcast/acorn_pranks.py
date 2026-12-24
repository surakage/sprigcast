"""Acorn Toss's scares and memes: more specials a viewer sets off from the Twitch extension (user 2026-12-23 "add
more throwables and louder sounds", "to scare", "and meme the streamer").

Scares (Bits by default):
    Ghost Scare   Quiltghost floats at the spot, whispering, then rushes right up to the screen with a shriek
    Bat Swarm     Dozebats burst out of the spot and flap off every way, screeching
    Spider Drop   Inkspin drops on its thread right over the spot, dangles, then zips back up
    Lights Out    the screen goes dark round the spot, eyes blink in the dark, then BOO!

Memes, stuck on the streamer (the viewer taps the middle of the streamer's face):
    Cool Shades, Clown Nose, Party Hat, Crown, Fancy Mustache, Googly Eyes
and meme sounds over the spot: Air Horn, Ba Dum Tss, Sad Trombone.

Everything is our own: the critters are the Critter Catch stage films, the rest is painted here once and kept, and
every sound is made here from nothing (no recordings, no meme pictures anyone owns). acorn_specials plays them.
"""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np

# id, name, star critter ("" none), seconds, Bits it starts at, what it does (the settings' tips): as SPECIALS
SCARES = (
    ("ghost", "Ghost Scare", "quiltghost", 3.0, 250, "Quiltghost whispers at the spot, then rushes up with a shriek"),
    ("bats", "Bat Swarm", "dozebat", 4.5, 100, "Dozebats burst out of the spot, screeching"),
    ("spider", "Spider Drop", "inkspin", 5.0, 100, "Inkspin drops on its thread over the spot"),
    ("dark", "Lights Out", "", 5.0, 250, "The lights go out, eyes blink in the dark, then BOO!"),
)
MEMES = (
    ("shades", "Cool Shades", "", 6.0, 50, "Pixel shades come down onto the streamer's eyes"),
    ("clown", "Clown Nose", "", 6.0, 25, "A red nose boings onto the streamer's nose"),
    ("party", "Party Hat", "", 6.0, 50, "A party hat lands on the streamer's head, with confetti"),
    ("crown", "Crown", "", 6.0, 100, "A golden crown comes down with a fanfare"),
    ("stache", "Fancy Mustache", "", 6.0, 25, "A curly mustache sticks under the streamer's nose"),
    ("googly", "Googly Eyes", "", 6.0, 25, "Two googly eyes wobble on the streamer's eyes"),
    ("airhorn", "Air Horn", "", 2.6, 100, "A big air horn blast over the spot"),
    ("rimshot", "Ba Dum Tss", "", 2.4, 25, "A drum and cymbal, for a bad joke"),
    ("womp", "Sad Trombone", "", 4.2, 50, "A rain cloud and a sad trombone over the spot"),
)
GROUP = {**{s[0]: "scare" for s in SCARES}, **{s[0]: "meme" for s in MEMES}}
STICKERS = ("shades", "clown", "party", "crown", "stache", "googly")  # stuck on the face (sized by Meme Size)
MEME_SIZES = {"small": 0.6, "medium": 1.0, "large": 1.6}
INK = "#2b1d12"
_PAINTED: dict[str, Any] = {}


def _base():
    from sprigcast import acorn_specials

    return acorn_specials


def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _fade(sp, t: float, tail: float = 0.5) -> float:
    return max(0.0, min(1.0, (sp.seconds - t) / tail))


def _put(d, key: str, image, cx: float, cy: float, width: float, turn: float = 0.0, opacity: float = 1.0,
         sx: float = 1.0, sy: float = 1.0, shadow: float = 0.0) -> None:
    """A painted picture centred on (cx, cy), `width` pixels wide (its own shape kept); `shadow`: how far below it
    falls its soft shadow (a share of its width), for things stuck on the streamer."""
    high = width * image.height() / max(1, image.width())
    if shadow and width > 4:
        d.save()
        d.translate(cx + width * shadow * 0.4, cy + width * shadow)
        if turn:
            d.rotate(turn)
        if sx != 1.0 or sy != 1.0:
            d.scale(sx, sy)
        d.opacity(opacity * 0.3)
        d.image(f"prank:shadow:{key}", _shadow(key, image), -width / 2, -high / 2, width, high)
        d.restore()
    d.save()
    d.translate(cx, cy)
    if turn:
        d.rotate(turn)
    if sx != 1.0 or sy != 1.0:
        d.scale(sx, sy)
    d.opacity(opacity)
    d.image(f"prank:{key}", image, -width / 2, -high / 2, width, high)
    d.restore()


def _say(d, key: str, image, cx: float, cy: float, high: float, **k) -> None:
    """A painted word centred on (cx, cy), `high` pixels tall (so short and long words match)."""
    _put(d, key, image, cx, cy, high * image.width() / max(1, image.height()), **k)


def face(sp, h: int) -> float:
    """How big the streamer's face is taken to be, in pixels (the Meme Size setting)."""
    return 0.26 * h * (sp.size or 1.0)


# Scares ------------------------------------------------------------------------------------------------------------

def ghost(d, sp, t: float, w: int, h: int) -> None:
    b = _base()
    cx, cy = sp.x * w, sp.y * h
    rush, hold = 1.0, 1.35
    if t < rush:  # small and see-through at the spot, bobbing
        tall = 0.18 * h
        b._critter(d, sp, "quiltghost", "idle", int(t * b.FILM_FPS), cx, cy + tall * 0.5 + math.sin(t * 5) * 10, tall,
                   opacity=0.45 + 0.35 * _ease(t / rush))
        return
    grow = _ease((t - rush) / (hold - rush))
    tall = 0.18 * h + (1.15 * h - 0.18 * h) * grow
    x = cx + (w / 2 - cx) * grow
    shake = math.sin(t * 90) * 18 * grow if t < sp.seconds - 0.4 else 0.0
    feet = cy + 0.09 * h + (h * 1.25 - cy - 0.09 * h) * grow
    b._critter(d, sp, "quiltghost", "alarm", int(t * b.FILM_FPS), x + shake, feet, tall, opacity=_fade(sp, t, 0.6))
    flash = 1 - abs(t - hold) / 0.12
    if flash > 0:  # a white flash as it hits the glass
        d.fill((255, 255, 255, int(150 * flash)), 0, 0, w, h)


def bats(d, sp, t: float, w: int, h: int) -> None:
    b = _base()
    d.fill((8, 6, 20, int(70 * min(1.0, t / 0.4) * _fade(sp, t, 0.8))), 0, 0, w, h)
    rnd = random.Random(sp.seed)
    cx, cy = sp.x * w, sp.y * h
    for n in range(14):
        start = rnd.uniform(0, 0.9)
        if t < start:
            continue
        ang = rnd.uniform(0, math.tau)
        speed = rnd.uniform(0.25, 0.45) * w
        age = t - start
        x = cx + math.cos(ang) * speed * age + math.sin(age * 4 + n) * 40
        y = cy + math.sin(ang) * speed * age * 0.7 - 60 * age + math.sin(age * 7 + n) * 25
        if not (-0.2 * w < x < 1.2 * w and -0.2 * h < y < 1.2 * h):
            continue
        tall = rnd.uniform(0.11, 0.18) * h * min(1.0, 0.3 + age * 1.5)
        b._critter(d, sp, "dozebat", "run", int(age * b.FILM_FPS * 1.4) + n * 3, x, y + tall * 0.5, tall,
                   flip=math.cos(ang) < 0)


def spider(d, sp, t: float, w: int, h: int) -> None:
    b = _base()
    cx, cy = sp.x * w, max(0.25 * h, sp.y * h)
    tall = 0.2 * h
    down, up = 1.3, sp.seconds - 0.7
    if t < down:  # drops, with a little bounce at the end of the thread
        e = t / down
        y = -tall + (cy + tall) * (1 - (1 - e) ** 3) + (math.sin(e * math.pi * 3) * 30 * e if e > 0.7 else 0)
    elif t < up:
        y = cy + math.sin((t - down) * 2.2) * 26
    else:
        y = cy - (cy + tall * 1.5) * _ease((t - up) / 0.5)
    sway = math.sin(t * 1.7) * 6
    top = y - tall * 0.9
    if top > 0:
        d.image("prank:thread", _thread(), cx + sway - 2, 0, 4, top)
    b._critter(d, sp, "inkspin", "idle" if down <= t < up else "flail", int(t * b.FILM_FPS), cx + sway, y, tall)


def dark(d, sp, t: float, w: int, h: int) -> None:
    boo, back = 3.4, 3.9
    shade = min(1.0, t / 0.6) if t < back else max(0.0, 1 - (t - back) / 1.0)
    cx, cy = sp.x * w, sp.y * h
    d.save()
    d.opacity(shade)
    d.image("prank:vignette", _vignette(), cx - w, cy - h, 2 * w, 2 * h)
    d.restore()
    rnd = random.Random(sp.seed)
    if 0.9 < t < boo:
        for n in range(7):
            ex, ey = rnd.uniform(0.08, 0.92) * w, rnd.uniform(0.1, 0.9) * h
            if abs(ex - cx) < 0.18 * w and abs(ey - cy) < 0.2 * h:
                continue
            born = 0.9 + n * 0.3
            if t < born:
                continue
            blink = 0.12 if (t - born) % 1.3 < 0.12 else 1.0
            _put(d, "eyes", _eyes(), ex, ey, 0.1 * h * rnd.uniform(0.8, 1.3), opacity=shade, sy=blink)
    if boo <= t < back + 0.6:
        k = (t - boo) / 0.18
        pop = 0.4 + 0.75 * _ease(k) - 0.15 * _ease(k - 1)
        _say(d, "boo", _word("BOO!", "#f4f1e8", 900), cx, cy, 0.36 * h * pop, turn=math.sin(t * 40) * 3,
             opacity=_fade(sp, t, 0.5))
        flash = 1 - (t - boo) / 0.15
        if flash > 0:
            d.fill((255, 255, 255, int(170 * flash)), 0, 0, w, h)


# Memes on the streamer -------------------------------------------------------------------------------------------

class Spot:
    """Where a meme sits on the streamer this moment, in pixels: the face's own points when the face finder sees a face
    near the viewer's tap (core.faces), else points laid out round the tap itself."""

    def __init__(self, cx, cy, s, tilt, eyes, nose, lip, top, tracked):
        self.cx, self.cy, self.s, self.tilt = cx, cy, s, tilt
        self.eyes, self.nose, self.lip, self.top, self.tracked = eyes, nose, lip, top, tracked


FOLLOW = 0.35  # how far a meme moves toward the face each frame (smooths the finder's jitter); a face that goes
# out of sight leaves the meme where it last was


def spot(sp, w: int, h: int, now: float | None = None) -> Spot:
    import time

    from sprigcast.core import faces

    now = time.monotonic() if now is None else now
    s = face(sp, h)
    x, y = sp.x * w, sp.y * h
    found = None
    if not sp.track.get("off"):
        faces.want(1.5, now)  # the finder looks only while a meme is up
        found = faces.nearest(sp.x, sp.y, now=now)
    if found is not None:
        bx, by, bw, bh = found["box"]
        if "eyes" in found:
            (lx, ly), (rx, ry) = found["eyes"]
            ex, ey = (lx + rx) / 2 * w, (ly + ry) / 2 * h
            gap = math.hypot((rx - lx) * w, (ry - ly) * h)
            want = {"s": gap / 0.44, "tilt": math.degrees(math.atan2((ry - ly) * h, (rx - lx) * w)), "ex": ex, "ey": ey}
        else:
            want = {"s": bw * w * 0.95, "tilt": 0.0, "ex": (bx + bw / 2) * w, "ey": (by + bh * 0.4) * h}
        nx, ny = found.get("nose", ((bx + bw / 2), (by + bh * 0.58)))
        want.update(nx=nx * w, ny=ny * h, top=by * h)
        mouth = found.get("mouth")
        want.update(lx=(nx + mouth[0]) / 2 * w if mouth else nx * w, ly=(ny + mouth[1]) / 2 * h if mouth else ny * h + 0.16 * want["s"])
        old = sp.track or {}
        k = 1.0 if not old.get("live") else FOLLOW
        sp.track = {key: old.get(key, v) + (v - old.get(key, v)) * k for key, v in want.items()}
        sp.track.update(live=True, seen=now)
    if sp.track.get("live"):
        tr = sp.track
        s2, tilt = tr["s"], tr["tilt"]
        a = math.radians(tilt)
        side = (math.cos(a) * 0.22 * s2, math.sin(a) * 0.22 * s2)
        eyes = ((tr["ex"] - side[0], tr["ey"] - side[1]), (tr["ex"] + side[0], tr["ey"] + side[1]))
        up = (math.sin(a), -math.cos(a))  # "up" on the tilted face
        top = (tr["ex"] + up[0] * (tr["ey"] - tr["top"] + 0.05 * s2), tr["ey"] + up[1] * (tr["ey"] - tr["top"] + 0.05 * s2))
        return Spot(tr["nx"], tr["ny"], s2, tilt, eyes, (tr["nx"], tr["ny"]), (tr["lx"], tr["ly"]), top, True)
    return Spot(x, y, s, 0.0, ((x - 0.22 * s, y - 0.12 * s), (x + 0.22 * s, y - 0.12 * s)), (x, y), (x, y + 0.16 * s),
                (x, y - 0.45 * s), False)


def _above(at: tuple[float, float], tilt: float, by: float) -> tuple[float, float]:
    a = math.radians(tilt)
    return at[0] + math.sin(a) * by, at[1] - math.cos(a) * by


def shades(d, sp, t: float, w: int, h: int) -> None:
    f = spot(sp, w, h)
    cx = (f.eyes[0][0] + f.eyes[1][0]) / 2
    cy = (f.eyes[0][1] + f.eyes[1][1]) / 2
    land = 1.2
    y = -0.1 * h + (cy + 0.1 * h) * min(1.0, t / land)  # slow and steady, then there
    _put(d, "shades", _shades(), cx, y, 1.05 * f.s, turn=f.tilt, opacity=_fade(sp, t), shadow=0.04 * min(1.0, t / 1.2))


def clown(d, sp, t: float, w: int, h: int) -> None:
    f = spot(sp, w, h)
    k = 1 + 0.45 * math.exp(-6 * t) * math.sin(t * 22)
    if t > 0.5:
        k += 0.3 * math.exp(-6 * (t - 0.5)) * math.sin((t - 0.5) * 22)
    _put(d, "nose", _nose(), f.nose[0], f.nose[1], 0.3 * f.s * min(1.0, t / 0.08), turn=f.tilt, sx=k, sy=2 - k,
         opacity=_fade(sp, t), shadow=0.12)


def party(d, sp, t: float, w: int, h: int) -> None:
    f = spot(sp, w, h)
    cx, cy = _above(f.top, f.tilt, 0.25 * f.s)
    land = 0.4
    y = -0.2 * h + (cy + 0.2 * h) * _ease(t / land)
    _put(d, "hat", _hat(), cx, y, 0.8 * f.s, turn=f.tilt - 8 + math.sin(t * 3) * 3, opacity=_fade(sp, t),
         shadow=0.05 * _ease(t / land))
    if t > land:
        rnd = random.Random(sp.seed)
        age = t - land
        bx, by = sp.track.setdefault("burst", (cx, cy))  # the confetti flies from where the hat landed
        for n in range(40):
            ang = rnd.uniform(-math.pi, 0)
            speed = rnd.uniform(300, 900)
            x = bx + math.cos(ang) * speed * age * 0.8
            y2 = by + math.sin(ang) * speed * age + 500 * age * age
            if y2 > h + 40:
                continue
            _put(d, f"confetti{n % 5}", _confetti(n % 5), x, y2, 34, turn=age * rnd.uniform(200, 600),
                 sy=abs(math.cos(age * rnd.uniform(5, 12))) + 0.1, opacity=_fade(sp, t, 1.0))


def crown(d, sp, t: float, w: int, h: int) -> None:
    f = spot(sp, w, h)
    cx, cy = _above(f.top, f.tilt, 0.27 * f.s)
    land = 0.8
    y = -0.2 * h + (cy + 0.2 * h) * _ease(t / land)
    _put(d, "crown", _crown(), cx, y, 0.95 * f.s, turn=f.tilt + math.sin(t * 2.5) * 2, opacity=_fade(sp, t),
         shadow=0.05 * _ease(t / land))
    if t > land:
        rnd = random.Random(sp.seed)
        for n in range(6):  # sparkles round it
            k = ((t - land) * 1.4 + n / 6) % 1
            _put(d, "spark", _spark(), cx + rnd.uniform(-0.5, 0.5) * f.s, cy + rnd.uniform(-0.3, 0.2) * f.s,
                 0.12 * f.s * math.sin(k * math.pi), turn=k * 90, opacity=_fade(sp, t))


def stache(d, sp, t: float, w: int, h: int) -> None:
    f = spot(sp, w, h)
    k = 1.6 - 0.6 * _ease(t / 0.15)
    _put(d, "stache", _stache(), f.lip[0], f.lip[1], 0.75 * f.s * k, turn=f.tilt + math.sin(t * 6) * 4 * math.exp(-t),
         opacity=_fade(sp, t), shadow=0.05)


def googly(d, sp, t: float, w: int, h: int) -> None:
    f = spot(sp, w, h)
    pop = _ease(t / 0.15)
    for n, (ex, ey) in enumerate(f.eyes):
        size = 0.36 * f.s * pop
        _put(d, "googly", _googly(), ex, ey, size, opacity=_fade(sp, t), shadow=0.08)
        since = t % 2.0  # a jiggle every 2 s, damped
        swing = math.exp(-3 * since) * math.sin(since * 14 + n)
        ang = math.pi / 2 + swing * 1.4  # the pupil hangs at the bottom and swings
        r = size * 0.2
        _put(d, "pupil", _pupil(), ex + math.cos(ang) * r, ey + math.sin(ang) * r, size * 0.5, opacity=_fade(sp, t))


def airhorn(d, sp, t: float, w: int, h: int) -> None:
    cx, cy = sp.x * w, sp.y * h
    blast = 0.1 <= t < 0.45 or 0.55 <= t < 0.9 or 1.0 <= t < 2.0
    shake = math.sin(t * 70) * 10 if blast else 0.0
    pop = _ease(t / 0.12) * _fade(sp, t, 0.4)
    _put(d, "horn", _horn(), cx - 0.3 * h + shake, cy + 0.06 * h + shake * 0.5, 0.3 * h * pop, turn=-4)
    beat = 1.0 + (0.08 * abs(math.sin(t * 30)) if blast else 0.0)
    _say(d, "bwamp", _word("BWAAAMP!", "#ffd23c", 1200), cx + 0.02 * h, cy - 0.27 * h, 0.2 * h * pop * beat,
         turn=-6 + shake * 0.3)


def rimshot(d, sp, t: float, w: int, h: int) -> None:
    cx, cy = sp.x * w, sp.y * h
    pop = _ease(t / 0.15) * _fade(sp, t, 0.4)
    _put(d, "drums", _drums(), cx + 0.26 * h, cy + 0.12 * h, 0.3 * h * pop)
    for n, (at, word) in enumerate(((0.12, "BA"), (0.42, "DUM"), (0.72, "TSS!"))):
        if t >= at:
            k = 1 + 0.25 * math.exp(-10 * (t - at))
            _say(d, f"word{n}", _word(word, "#fff6e6", 700), cx + (n - 1) * 0.28 * h, cy - 0.2 * h - (n == 2) * 0.02 * h,
                 0.17 * h * k * (1.25 if n == 2 else 1.0), turn=(n - 1) * 6, opacity=_fade(sp, t, 0.4))


def womp(d, sp, t: float, w: int, h: int) -> None:
    cx, cy = sp.x * w, sp.y * h - 0.3 * h
    come = _ease(t / 0.5)
    fade = _fade(sp, t, 0.6)
    _put(d, "cloud", _cloud(), cx, cy - (1 - come) * 0.3 * h, 0.4 * h, opacity=fade)
    rnd = random.Random(sp.seed)
    if t > 0.4:
        for n in range(12):
            k = ((t - 0.4) * 1.6 + rnd.random()) % 1
            _put(d, "drop", _drop(), cx + rnd.uniform(-0.16, 0.16) * h, cy + 0.05 * h + k * 0.3 * h, 0.028 * h,
                 opacity=fade * (1 - k))
    if t > 0.3:
        _say(d, "wompword", _word("womp womp", "#c9d6e8", 1200), cx, cy + 0.53 * h, 0.16 * h * _ease((t - 0.3) / 0.3),
             opacity=fade)


DRAW = {"ghost": ghost, "bats": bats, "spider": spider, "dark": dark, "shades": shades, "clown": clown,
        "party": party, "crown": crown, "stache": stache, "googly": googly, "airhorn": airhorn, "rimshot": rimshot,
        "womp": womp}


# Painted pictures (once each) -------------------------------------------------------------------------------------

def rest() -> None:
    """Lets go of every picture painted here (painted again the next time one plays)."""
    _PAINTED.clear()


def _paint(key: str, w: int, h: int, how):
    if key not in _PAINTED:
        image, p = _base()._canvas(w, h)
        try:
            how(p)
        finally:
            p.end()
        _PAINTED[key] = image
    return _PAINTED[key]


def _asset(name: str):
    """A prop modelled in Blender (tools/critter_art/models/props.py), or None (then it's painted here)."""
    key = f"asset:{name}"
    if key not in _PAINTED:
        from PySide6.QtGui import QImage

        path = _base()._art(f"pranks/{name}")
        image = QImage(str(path))
        _PAINTED[key] = None if image.isNull() else image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    return _PAINTED[key]


def _shadow(key: str, image):
    """The picture's own shape in soft black: its shadow on the streamer."""
    name = f"shadow:{key}"
    if name not in _PAINTED:
        from PySide6.QtGui import QColor, QPainter

        made = image.copy()
        p = QPainter(made)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(made.rect(), QColor(10, 6, 4))
        p.end()
        _PAINTED[name] = made
    return _PAINTED[name]


def _pen(colour: str = INK, width: float = 8):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    pen = QPen(QColor(colour), width)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _thread():
    from PySide6.QtGui import QColor

    return _paint("thread", 4, 64, lambda p: p.fillRect(1, 0, 2, 64, QColor(235, 240, 255, 220)))


def _vignette():
    """Dark everywhere but a soft hole in the middle (drawn twice the screen's size round the spot)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QRadialGradient

    def how(p):
        g = QRadialGradient(QPointF(256, 144), 256)
        g.setColorAt(0.0, QColor(4, 3, 12, 0))
        g.setColorAt(0.12, QColor(4, 3, 12, 40))
        g.setColorAt(0.3, QColor(4, 3, 12, 238))
        g.setColorAt(1.0, QColor(4, 3, 12, 250))
        p.fillRect(0, 0, 512, 288, g)

    return _paint("vignette", 512, 288, how)


def _eyes():
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QRadialGradient

    def how(p):
        for x in (60, 196):
            g = QRadialGradient(QPointF(x, 64), 60)
            g.setColorAt(0, QColor(255, 236, 120, 255))
            g.setColorAt(0.45, QColor(255, 190, 40, 230))
            g.setColorAt(1, QColor(255, 120, 0, 0))
            p.setPen(_pen("#00000000", 0))
            p.setBrush(g)
            p.drawEllipse(QPointF(x, 64), 58, 40)
            p.setBrush(QColor(20, 10, 0))
            p.drawEllipse(QPointF(x, 64), 7, 26)

    return _paint("eyes", 256, 128, how)


def _word(text: str, colour: str, width: int):
    """Comic lettering: a heavy rounded face filled light to rich, a thick ink line, a solid dropped edge below it
    (so it stands off the stream) and a glint along the top of each letter."""
    key = f"word:{text}:{colour}:{width}"
    if key in _PAINTED:
        return _PAINTED[key]
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QFontMetricsF,
        QLinearGradient,
        QPainterPath,
        QPainterPathStroker,
    )

    from sprigcast.core import painted

    font = QFont((painted.brand_fonts() or ["Nunito"])[0])
    font.setPixelSize(200)
    font.setWeight(QFont.Weight.Black)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 6)
    m = QFontMetricsF(font)
    pad, drop = 46, 18
    wide, high = int(m.horizontalAdvance(text) + 2 * pad), int(m.ascent() + m.descent() + 2 * pad + drop)
    path = QPainterPath()
    path.addText(QPointF(pad, pad + m.ascent()), font, text)
    top, bottom = path.boundingRect().top(), path.boundingRect().bottom()
    face = QColor(colour)
    deep = face.darker(165)
    light = face.lighter(135)

    def how(p):
        stroker = QPainterPathStroker()
        stroker.setWidth(34)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        outline = stroker.createStroke(path).united(path)
        p.setPen(_pen("#00000000", 0))
        for k in range(drop, 0, -2):  # the dropped edge, in ink
            p.setBrush(QColor(INK))
            p.drawPath(outline.translated(k * 0.35, k))
        p.setBrush(QColor(INK))
        p.drawPath(outline)
        for k in range(10, 0, -2):  # the letters' own side, a darker tone
            p.setBrush(deep)
            p.drawPath(path.translated(k * 0.35, k))
        g = QLinearGradient(0, top, 0, bottom)
        g.setColorAt(0.0, light)
        g.setColorAt(0.55, face)
        g.setColorAt(1.0, face.darker(118))
        p.setBrush(g)
        p.drawPath(path)
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawPath(path.subtracted(path.translated(3, 9)))  # the glint along the top of each letter

    image = _paint(key, wide, high, how)
    if wide > width:
        image = image.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        _PAINTED[key] = image
    return image


def _shades():
    """Pixel shades: square black pixels with a few white glints, our own drawing."""
    found = _asset("shades")
    if found is not None:
        return found
    from PySide6.QtGui import QColor

    rows = ("XXXXXXXXXXXXXXXXXXXXXX",
            "XXXXXXXXXXXXXXXXXXXXXX",
            "..XWWXXXXX..XWWXXXXX..",
            "..XXWWXXXX..XXWWXXXX..",
            "...XXXXXX....XXXXXX...",
            "....XXXX......XXXX....")
    cell = 24

    def how(p):
        for r, row in enumerate(rows):
            for c, ch in enumerate(row):
                if ch == "X":
                    p.fillRect(c * cell, r * cell, cell, cell, QColor(12, 12, 14))
                elif ch == "W":
                    p.fillRect(c * cell, r * cell, cell, cell, QColor(250, 250, 250))

    return _paint("shades", 22 * cell, 6 * cell, how)


def _nose():
    found = _asset("clown")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QRadialGradient

    def how(p):
        g = QRadialGradient(QPointF(100, 92), 130)
        g.setColorAt(0, QColor("#ff6a5c"))
        g.setColorAt(0.6, QColor("#e0201e"))
        g.setColorAt(1, QColor("#8a0d10"))
        p.setPen(_pen(INK, 8))
        p.setBrush(g)
        p.drawEllipse(QPointF(128, 128), 116, 116)
        p.setPen(_pen("#00000000", 0))
        p.setBrush(QColor(255, 255, 255, 210))
        p.drawEllipse(QPointF(88, 80), 30, 20)

    return _paint("nose", 256, 256, how)


def _hat():
    found = _asset("party")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath

    def how(p):
        cone = QPainterPath(QPointF(160, 40))
        cone.lineTo(QPointF(290, 380))
        cone.quadTo(QPointF(160, 420), QPointF(30, 380))
        cone.closeSubpath()
        p.setPen(_pen(INK, 9))
        p.setBrush(QColor("#5a7df0"))
        p.drawPath(cone)
        p.save()
        p.setClipPath(cone)
        p.setPen(_pen("#00000000", 0))
        for n, colour in enumerate(("#f6c445", "#f06292", "#f6c445", "#f06292", "#f6c445")):
            y = 90 + n * 66
            band = QPainterPath(QPointF(0, y))
            band.lineTo(QPointF(320, y - 40))
            band.lineTo(QPointF(320, y - 16))
            band.lineTo(QPointF(0, y + 24))
            band.closeSubpath()
            p.setBrush(QColor(colour))
            p.drawPath(band)
        p.restore()
        p.setPen(_pen(INK, 9))
        p.setBrush(QColor(0, 0, 0, 0))
        p.drawPath(cone)
        p.setBrush(QColor("#fff2a8"))
        for n in range(9):  # the pom-pom
            a = n / 9 * math.tau
            p.drawEllipse(QPointF(160 + math.cos(a) * 22, 40 + math.sin(a) * 22), 18, 18)
        p.setPen(_pen("#00000000", 0))
        p.drawEllipse(QPointF(160, 40), 28, 28)

    return _paint("hat", 320, 430, how)


def _crown():
    found = _asset("crown")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QLinearGradient, QPainterPath

    def how(p):
        path = QPainterPath(QPointF(40, 250))
        for x, y in ((20, 70), (110, 160), (200, 30), (290, 160), (380, 70), (360, 250)):
            path.lineTo(QPointF(x, y))
        path.closeSubpath()
        g = QLinearGradient(0, 30, 0, 260)
        g.setColorAt(0, QColor("#fff1a0"))
        g.setColorAt(0.5, QColor("#f2c230"))
        g.setColorAt(1, QColor("#b07a10"))
        p.setPen(_pen(INK, 9))
        p.setBrush(g)
        p.drawPath(path)
        p.setBrush(QColor("#d0961c"))
        p.drawRoundedRect(36, 220, 328, 52, 14, 14)
        for x, colour in ((110, "#e23a5a"), (200, "#3aa0e2"), (290, "#3ad07a")):
            p.setBrush(QColor(colour))
            p.drawEllipse(QPointF(x, 246), 17, 17)
        p.setBrush(QColor("#fff7d6"))
        for x, y in ((20, 70), (200, 30), (380, 70)):
            p.drawEllipse(QPointF(x, y), 16, 16)

    return _paint("crown", 400, 290, how)


def _spark():
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    def how(p):
        p.setPen(_pen("#00000000", 0))
        p.setBrush(QColor(255, 250, 220))
        s, c = 60, 64
        p.drawPolygon([QPointF(c, c - s), QPointF(c + s * 0.2, c - s * 0.2), QPointF(c + s, c),
                       QPointF(c + s * 0.2, c + s * 0.2), QPointF(c, c + s), QPointF(c - s * 0.2, c + s * 0.2),
                       QPointF(c - s, c), QPointF(c - s * 0.2, c - s * 0.2)])

    return _paint("spark", 128, 128, how)


def _stache():
    found = _asset("stache")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath

    def how(p):
        path = QPainterPath(QPointF(200, 60))
        for side in (1, -1):
            def x(v: float, side: int = side) -> float:
                return 200 + side * v

            path.moveTo(QPointF(200, 56))
            path.cubicTo(QPointF(x(60), 20), QPointF(x(130), 40), QPointF(x(150), 80))
            path.cubicTo(QPointF(x(165), 105), QPointF(x(195), 100), QPointF(x(190), 60))
            path.cubicTo(QPointF(x(215), 95), QPointF(x(190), 150), QPointF(x(140), 130))
            path.cubicTo(QPointF(x(100), 118), QPointF(x(50), 120), QPointF(200, 100))
            path.closeSubpath()
        p.setPen(_pen(INK, 7))
        p.setBrush(QColor("#4a2c18"))
        p.drawPath(path)
        p.setPen(_pen("#8a5a36", 5))
        for side in (1, -1):
            p.drawLine(QPointF(200 + side * 40, 70), QPointF(200 + side * 110, 70))

    return _paint("stache", 400, 170, how)


def _googly():
    found = _asset("googly")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    def how(p):
        p.setPen(_pen(INK, 9))
        p.setBrush(QColor("#fbfbf8"))
        p.drawEllipse(QPointF(128, 128), 118, 118)
        p.setPen(_pen("#00000000", 0))
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(90, 84), 22, 14)

    return _paint("googly", 256, 256, how)


def _pupil():
    found = _asset("pupil")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    def how(p):
        p.setPen(_pen("#00000000", 0))
        p.setBrush(QColor(14, 14, 18))
        p.drawEllipse(QPointF(64, 64), 62, 62)
        p.setBrush(QColor(255, 255, 255, 200))
        p.drawEllipse(QPointF(44, 42), 12, 9)

    return _paint("pupil", 128, 128, how)


def _confetti(n: int):
    found = _asset(f"confetti{n}")
    if found is not None:
        return found
    from PySide6.QtGui import QColor

    colour = ("#f6c445", "#f06292", "#5a7df0", "#4fd88f", "#ff8a3d")[n]
    return _paint(f"confetti:{n}", 24, 40, lambda p: p.fillRect(0, 0, 24, 40, QColor(colour)))


def _horn():
    found = _asset("airhorn")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QLinearGradient, QPainterPath

    def how(p):
        p.setPen(_pen(INK, 9))
        g = QLinearGradient(0, 120, 0, 380)
        g.setColorAt(0, QColor("#ff5a4a"))
        g.setColorAt(1, QColor("#a8161a"))
        p.setBrush(g)
        p.drawRoundedRect(40, 150, 170, 240, 30, 30)  # the can
        p.setBrush(QColor("#2e2e36"))
        p.drawRoundedRect(70, 110, 110, 50, 12, 12)  # its button
        bell = QPainterPath(QPointF(150, 120))
        bell.lineTo(QPointF(260, 120))
        bell.cubicTo(QPointF(330, 110), QPointF(380, 40), QPointF(410, 20))
        bell.lineTo(QPointF(410, 240))
        bell.cubicTo(QPointF(380, 210), QPointF(330, 150), QPointF(260, 150))
        bell.lineTo(QPointF(150, 150))
        bell.closeSubpath()
        g2 = QLinearGradient(0, 20, 0, 240)
        g2.setColorAt(0, QColor("#fff1a0"))
        g2.setColorAt(1, QColor("#c8901c"))
        p.setBrush(g2)
        p.drawPath(bell)
        p.setPen(_pen("#00000000", 0))
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawRoundedRect(62, 180, 24, 160, 12, 12)

    return _paint("horn", 420, 400, how)


def _drums():
    found = _asset("drums")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QLinearGradient

    def how(p):
        p.setPen(_pen(INK, 8))
        p.drawLine(QPointF(330, 120), QPointF(330, 380))  # the cymbal's stand
        p.drawLine(QPointF(330, 380), QPointF(290, 420))
        p.drawLine(QPointF(330, 380), QPointF(370, 420))
        g = QLinearGradient(240, 0, 420, 0)
        g.setColorAt(0, QColor("#fff1a0"))
        g.setColorAt(1, QColor("#c8901c"))
        p.setBrush(g)
        p.drawEllipse(QRectF(230, 96, 200, 46))
        p.setBrush(QColor("#e8eef5"))  # the snare
        p.drawRect(QRectF(40, 250, 220, 110))
        p.setBrush(QColor("#d83a3a"))
        p.drawRect(QRectF(40, 270, 220, 70))
        p.setBrush(QColor("#f4f4f0"))
        p.drawEllipse(QRectF(40, 225, 220, 52))
        p.setPen(_pen(INK, 10))
        p.drawLine(QPointF(70, 120), QPointF(170, 240))  # sticks
        p.drawLine(QPointF(240, 110), QPointF(150, 238))

    return _paint("drums", 440, 440, how)


def _cloud():
    found = _asset("cloud")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    def how(p):
        blobs = ((110, 150, 70), (190, 110, 90), (280, 140, 75), (340, 170, 52), (60, 180, 46), (200, 180, 70))
        p.setPen(_pen("#3b4452", 9))
        p.setBrush(QColor("#8d98a8"))
        for x, y, r in blobs:
            p.drawEllipse(QPointF(x, y), r, r)
        p.setPen(_pen("#00000000", 0))
        for x, y, r in blobs:
            p.setBrush(QColor("#8d98a8"))
            p.drawEllipse(QPointF(x, y), r - 5, r - 5)
        p.setBrush(QColor("#aab4c2"))
        p.drawEllipse(QPointF(170, 90), 40, 26)

    return _paint("cloud", 400, 260, how)


def _drop():
    found = _asset("drop")
    if found is not None:
        return found
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath

    def how(p):
        path = QPainterPath(QPointF(16, 0))
        path.cubicTo(QPointF(30, 24), QPointF(30, 40), QPointF(16, 46))
        path.cubicTo(QPointF(2, 40), QPointF(2, 24), QPointF(16, 0))
        p.setPen(_pen("#2d5e9a", 3))
        p.setBrush(QColor("#7fb8f0"))
        p.drawPath(path)

    return _paint("drop", 32, 48, how)


def _googly_icon():
    from PySide6.QtCore import QRectF

    def how(p):
        p.drawImage(QRectF(0, 0, 256, 256), _googly())
        p.drawImage(QRectF(90, 120, 110, 110), _pupil())

    return _paint("googly-icon", 256, 256, how)


def icon(sid: str):
    """The extension's picture for a prank with no star critter."""
    return {"dark": lambda: _word("BOO!", "#f4f1e8", 600), "shades": _shades, "clown": _nose, "party": _hat,
            "crown": _crown, "stache": _stache, "googly": _googly_icon, "airhorn": _horn, "rimshot": _drums,
            "womp": _cloud}.get(sid, _nose)()


# Sound: when each sound starts, and the sounds (made once, loud and clear) --------------------------------------

CUES = {"ghost": ((0.0, "whisper"), (0.98, "shriek")), "bats": ((0.0, "flaps"), (0.05, "screech"), (0.6, "screech"),
                                                                 (1.3, "screech"), (2.1, "screech")),
        "spider": ((0.0, "creak"), (1.25, "sting")), "dark": ((0.0, "hum"), (3.38, "boo")),
        "shades": ((1.15, "bassdrop"),), "clown": ((0.02, "honk"), (0.5, "honk")),
        "party": ((0.38, "pop"), (0.45, "partyhorn")), "crown": ((0.3, "fanfare"),), "stache": ((0.12, "ding"),),
        "googly": ((0.0, "boing"), (2.0, "boing"), (4.0, "boing")), "airhorn": ((0.1, "airhorn"),),
        "rimshot": ((0.1, "rimshot"),), "womp": ((0.2, "trombone"),)}


def sfx(name: str, rate: int) -> np.ndarray | None:
    """A prank's sound (mono, peak 1), or None when it isn't one of these."""
    R = rate
    rnd = np.random.default_rng(len(name) * 17 + 3)

    def tt(seconds: float) -> np.ndarray:
        return np.arange(int(R * seconds), dtype=np.float32) / R

    def smooth(x: np.ndarray, k: int) -> np.ndarray:
        return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same").astype(np.float32)

    def tone(f: np.ndarray, shape: str = "sine") -> np.ndarray:
        phase = 2 * np.pi * np.cumsum(f) / R
        if shape == "saw":
            return ((phase / np.pi) % 2 - 1).astype(np.float32)
        if shape == "square":
            return np.sign(np.sin(phase)).astype(np.float32)
        return np.sin(phase).astype(np.float32)

    def env(t: np.ndarray, attack: float, release: float) -> np.ndarray:
        return np.minimum(1.0, t / max(1e-3, attack)) * np.exp(-np.maximum(0.0, t - attack) / max(1e-3, release))

    def put(out: np.ndarray, at: float, part: np.ndarray) -> None:
        i = int(at * R)
        out[i:i + len(part)] += part[:max(0, len(out) - i)]

    def noise(n: int) -> np.ndarray:
        return rnd.standard_normal(n).astype(np.float32)

    if name == "whisper":  # breathy, wobbling hiss
        t = tt(1.0)
        mono = smooth(noise(len(t)), 3) - smooth(noise(len(t)), 30)
        mono = mono * (0.5 + 0.5 * np.sin(2 * np.pi * 5 * t)) * np.sin(np.pi * t) * 0.6
    elif name == "shriek":  # a high, rough scream that slides up
        t = tt(1.1)
        f = 1300 + 900 * np.minimum(1, t / 0.25) + 60 * np.sin(2 * np.pi * 9 * t)
        mono = tone(f, "saw") * 0.5 + tone(f * 1.5) * 0.3 + smooth(noise(len(t)), 2) * 0.3
        mono = smooth(mono, 3) * env(t, 0.02, 0.5)
    elif name == "screech":  # a bat's quick chirps
        mono = np.zeros(int(R * 0.4), np.float32)
        for k in range(3):
            t = tt(0.07)
            put(mono, k * 0.11, tone(5200 - 30000 * t) * np.sin(np.pi * t / 0.07) * 0.8)
    elif name == "flaps":  # many wings
        t = tt(3.8)
        mono = smooth(noise(len(t)), 40) * 3 * (0.4 + 0.6 * np.abs(np.sin(2 * np.pi * 7 * t))) * \
            np.minimum(1, t / 0.2) * np.minimum(1, (3.8 - t) / 1.0)
    elif name == "creak":  # a long creepy slide down, wavering
        t = tt(1.3)
        f = 900 * np.exp(-1.2 * t) + 40 * np.sin(2 * np.pi * 6 * t)
        mono = (tone(f) * 0.6 + tone(f * 2.02) * 0.25) * env(t, 0.1, 0.8)
    elif name == "sting":  # a horror stab: notes a half step apart, all at once
        t = tt(1.6)
        mono = sum(tone(np.full(len(t), f), "saw") for f in (220, 233.1, 311.1, 466.2, 493.9)) / 5
        mono = smooth(mono, 4) * env(t, 0.008, 0.6) + smooth(noise(len(t)), 2) * env(t, 0.003, 0.05) * 0.5
    elif name == "hum":  # a low drone with a slow beat
        t = tt(3.4)
        mono = (tone(np.full(len(t), 55.0)) + tone(np.full(len(t), 58.3)) + tone(np.full(len(t), 110.5)) * 0.4) / 2.4
        mono = mono * np.minimum(1, t / 1.0) * np.minimum(1, (3.4 - t) / 0.2)
    elif name == "boo":  # BOO: the stab with a deep boom under it
        t = tt(1.6)
        boom = tone(110 * np.exp(-2.5 * t)) * env(t, 0.005, 0.4)
        stab = sum(tone(np.full(len(t), f), "saw") for f in (233.1, 246.9, 349.2, 370.0)) / 4
        mono = boom * 0.8 + smooth(stab, 4) * env(t, 0.005, 0.5) * 0.6
    elif name == "bassdrop":  # a short rise, then a deep drop
        mono = np.zeros(int(R * 1.5), np.float32)
        t = tt(0.25)
        put(mono, 0.0, smooth(noise(len(t)), 4) * (t / 0.25) ** 2 * 0.4)
        t = tt(1.25)
        put(mono, 0.25, (tone(70 * np.exp(-0.9 * t) + 30) + tone(140 * np.exp(-0.9 * t) + 60) * 0.3) * env(t, 0.005, 0.5))
    elif name == "honk":  # a squeezed bike horn
        t = tt(0.32)
        f = 420 + 40 * np.minimum(1, t / 0.05)
        mono = smooth(tone(f, "square") * 0.6 + tone(f * 2, "saw") * 0.3, 6) * env(t, 0.01, 0.14)
    elif name == "pop":  # a popper
        t = tt(0.12)
        mono = (noise(len(t)) * 0.8 + tone(np.full(len(t), 180.0)) * 0.6) * env(t, 0.001, 0.03)
    elif name == "partyhorn":  # a party blower: buzzy, rising a little
        t = tt(0.75)
        f = 480 + 80 * np.minimum(1, t / 0.2)
        mono = smooth(tone(f, "saw") * 0.7 + tone(f * 1.01, "square") * 0.3, 4) * np.minimum(1, t / 0.04) * \
            np.minimum(1, (0.75 - t) / 0.1)
    elif name == "fanfare":  # brass up a chord, the last note long
        mono = np.zeros(int(R * 1.8), np.float32)
        for k, (f, at, long) in enumerate(((392.0, 0.0, 0.18), (523.3, 0.18, 0.18), (659.3, 0.36, 0.18),
                                           (784.0, 0.54, 1.2))):
            t = tt(long)
            brass = smooth(tone(np.full(len(t), f) * (1 + 0.004 * np.sin(2 * np.pi * 5 * t)), "saw"), 5)
            put(mono, at, brass * np.minimum(1, t / 0.02) * np.minimum(1, (long - t) / 0.08) * 0.7)
    elif name == "ding":  # a posh little bell
        t = tt(1.2)
        mono = (tone(np.full(len(t), 2093.0)) * 0.6 + tone(np.full(len(t), 5230.0)) * 0.2) * env(t, 0.002, 0.35)
    elif name == "boing":  # a spring
        t = tt(0.8)
        f = 260 + 140 * np.sin(2 * np.pi * 14 * t) * np.exp(-3 * t) + 120 * np.exp(-6 * t)
        mono = tone(f) * env(t, 0.004, 0.3)
    elif name == "airhorn":  # three blasts, the last long
        mono = np.zeros(int(R * 2.0), np.float32)
        for at, long in ((0.0, 0.33), (0.45, 0.33), (0.9, 1.05)):
            t = tt(long)
            f = 466.0 * (1 - 0.03 * t / long)
            blast = sum(tone(f * r, "saw") * a for r, a in ((1, 0.5), (1.004, 0.4), (1.498, 0.35), (2.0, 0.2)))
            put(mono, at, smooth(blast, 3) * np.minimum(1, t / 0.01) * np.minimum(1, (long - t) / 0.05))
    elif name == "rimshot":  # ba (snare), dum (tom), tss (cymbal)
        mono = np.zeros(int(R * 2.0), np.float32)
        t = tt(0.2)
        put(mono, 0.02, (noise(len(t)) * 0.6 + tone(np.full(len(t), 200.0)) * 0.5) * env(t, 0.001, 0.06))
        t = tt(0.3)
        put(mono, 0.32, tone(140 * np.exp(-2 * t)) * env(t, 0.002, 0.1))
        t = tt(1.4)
        hiss = noise(len(t)) - smooth(noise(len(t)), 3)
        put(mono, 0.62, hiss * env(t, 0.002, 0.45) * 0.7)
    elif name == "trombone":  # wah wah wah waaah: four notes stepping down, the last one wobbling
        mono = np.zeros(int(R * 3.4), np.float32)
        for k, (f, long) in enumerate(((293.7, 0.45), (277.2, 0.45), (261.6, 0.45), (246.9, 1.5))):
            t = tt(long)
            wob = 1 + (0.03 * np.sin(2 * np.pi * 6 * t) if k == 3 else 0 * t)
            horn = smooth(tone(f * wob - (8 * t if k == 3 else 0 * t), "saw"), 8)
            wah = 0.4 + 0.6 * np.minimum(1, t / 0.12)  # the mute opening
            put(mono, k * 0.5, horn * wah * np.minimum(1, (long - t) / 0.1) * 0.7)
    else:
        return None
    return np.asarray(mono, np.float32)
