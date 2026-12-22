"""Alert stages (user 2026-12-20, "when i add a video or gif it should show like how streamlabs do there alerts"): an
alert drawn as its picture (a GIF, image or video) and big outlined words, laid out one of a few ways or by X and Y
offsets, optionally on a moving scene (a beach, snowy pines, fireflies...: our own art, drawn here). Ideas only;
no other app's code or art.

Light on purpose: a stage is drawn on the pictures lane (painted.Aside), at most STAGE_FPS times a second and only
while its alert shows; still once the words have come in and nothing moves (no scene, no moving picture, no
looping text animation). The scenes are a few dozen vector shapes, no blur, no glow stack.

Nothing is drawn outside the stage's box: the box is worked out from the layout before anything is drawn, the words
are fitted to their room (smaller, then two lines) with margin for their animation, and every part is clipped to it.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, replace
from typing import Any

STAGE_W = 900  # every stage is this wide (units), as the alert card's box
PAD = 18  # air around the parts, room for a bouncing or growing line too
GAP = 14
STAGE_FPS = 15  # (about 7 ms a picture with a scene, on the pictures lane: light while an alert shows)
SCENE_H = 430  # a scene's stage height (its banner plus what hangs off it)
BANNER = (150.0, 110.0, 600.0, 270.0)  # x, y, w, h of a scene's banner inside its stage
BIG_PX, SMALL_PX, TITLE_PX = 56, 24, 46
LEAST_BIG, LEAST_SMALL = 22, 13
ANIM_ROOM = 0.9  # the words fill at most this share of their room: Pop and Wiggle grow into the rest
IN_S, OUT_S, TEXT_IN_S = 0.45, 0.4, 0.45

LAYOUTS = (("over", "Text Over Picture"), ("above", "Picture Above Text"), ("below", "Text Above Picture"),
           ("left", "Picture to the Left"), ("manual", "Manual (X and Y)"), ("card", "Card on Picture"))
TEXT_ANIMS = (("none", "None"), ("pop", "Pop"), ("bounce", "Bounce"), ("wiggle", "Wiggle"), ("pulse", "Pulse"),
              ("wave", "Wave"))
COMES = (("fade", "Fade"), ("zoom", "Zoom"), ("slide", "Slide Up"), ("none", "None"))
FONTS = (("", "Style's Font"), ("Nunito", "Nunito"), ("Pacifico", "Pacifico"), ("Pixelify Sans", "Pixelify Sans"),
         ("Press Start 2P", "Press Start 2P"))


@dataclass(frozen=True)
class TextStyle:
    fill: str
    edge: str
    font: str = "Nunito"
    edge_w: float = 0.2  # the outline, a share of the words' size
    small_edge_w: float = 0.2  # the message line's outline, a share of its size
    small: str = "#ffffff"
    title: str = "#fff4c2"
    title_edge: str = "#7a1020"


# Ready-made text styles: a starting point; Text Color, Outline, Font and Size change any part of one
TEXT_STYLES: dict[str, TextStyle] = {
    "Sunny": TextStyle("#ffcc33", "#a8320c", title="#ffe08a", title_edge="#7a1020"),
    "Snow": TextStyle("#ffffff", "#24407a", title="#ffffff", title_edge="#24407a"),
    "Canopy": TextStyle("#fff3a0", "#173d2a", title="#d8b24c", title_edge="#0e2a1e"),
    "Ember": TextStyle("#fff3e0", "#8a3a0c", title="#fff3e0", title_edge="#8a3a0c"),
    "Bubblegum": TextStyle("#ffd1ec", "#b0186e", title="#ffffff", title_edge="#b0186e"),
    "Neon": TextStyle("#7df9ff", "#6a00a8", title="#ff9df5", title_edge="#3a0060"),
    "Clean": TextStyle("#ffffff", "#111111", edge_w=0.12, title="#ffffff", title_edge="#111111"),
    "Party": TextStyle("#ffffff", "#5b2a9e", title="#ffe066", title_edge="#5b2a9e"),
    "Pixel": TextStyle("#ffd866", "#0b1a12", font="Press Start 2P", edge_w=0.16, title="#4fc3f7",
                       title_edge="#0b1a12"),
    "Script": TextStyle("#ffffff", "#7a1020", font="Pacifico", edge_w=0.16, title="#ffffff", title_edge="#7a1020"),
}
TEXT_STYLE_NAMES = (("", "Match the Scene"), *((n, n) for n in TEXT_STYLES))


# Fonts ----------------------------------------------------------------------------------------------------------

def family(name: str) -> str:
    """A font family Qt can draw: the bundled ones loaded once (Nunito, Pacifico, Pixelify Sans, Press Start 2P)."""
    from sprigcast.core import painted, style

    painted.brand_fonts()
    found = style.bundled_family(name.lower()) if name.lower() in style.BUNDLED_FONTS else ""
    return found or name or "Nunito"


def _font(name: str, px: float, weight: int = 900):
    from PySide6.QtGui import QFont

    f = QFont(family(name))
    f.setPixelSize(max(1, round(px)))
    f.setWeight(QFont.Weight(weight))
    return f


def _colour(text: str, fallback: str):
    from PySide6.QtGui import QColor

    c = QColor(str(text or "").strip() or fallback)
    if not c.isValid():
        c = QColor(fallback)
    if len(str(text or "").strip()) == 9 and str(text).startswith("#"):  # #rrggbbaa as the rest of SprigCast
        s = str(text).strip()
        c = QColor(int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16), int(s[7:9], 16))
    return c


# Words: fitted to their room, outlined --------------------------------------------------------------------------

@dataclass
class Words:
    lines: list[str]
    px: float
    small: list[str]
    small_px: float
    w: float
    h: float


def _wrap(text: str, font, room: float, most: int) -> list[str] | None:
    """`text` on at most `most` lines that each fit `room`, or None."""
    from PySide6.QtGui import QFontMetricsF

    m = QFontMetricsF(font)
    if m.horizontalAdvance(text) <= room:
        return [text]
    if most < 2:
        return None
    parts = text.split()
    best = None
    for cut in range(1, len(parts)):
        a, b = " ".join(parts[:cut]), " ".join(parts[cut:])
        wide = max(m.horizontalAdvance(a), m.horizontalAdvance(b))
        if wide <= room and (best is None or wide < best[0]):
            best = (wide, [a, b])
    return best[1] if best else None


def _fit(text: str, name: str, px: float, least: float, room: float, most: int, weight: int, edge: float):
    """(lines, px): the biggest size from px down to least where it fits, on one line or two; at the least size a
    line still too long is cut with "…" (a Twitch name has no spaces to break at)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF

    if not text:
        return [], px
    size = px
    while True:
        font = _font(name, size, weight)
        lines = _wrap(text, font, room - size * edge * 2, most)
        if lines is not None:
            return lines, size
        if size <= least:
            m = QFontMetricsF(font)
            two = _wrap(text, font, 1e9, 1) or [text]
            return [m.elidedText(two[0], Qt.TextElideMode.ElideRight, room - size * edge * 2)], size
        size = max(least, size * 0.92)


def fit_words(big: str, small: str, style: TextStyle, font: str, scale: float, room: float, small_font: str = "",
              small_k: float = 1.0) -> Words:
    """small_font: the sub message's own ("": the big message's); small_k: its size, a share of the usual."""
    from PySide6.QtGui import QFontMetricsF

    name = font or style.font
    small_font = small_font or name
    room = max(40.0, room * ANIM_ROOM)
    lines, px = _fit(big, name, BIG_PX * scale, LEAST_BIG, room, 2, 900, style.edge_w)
    small_lines, spx = _fit(small, small_font, SMALL_PX * min(scale, 1.4) * small_k, LEAST_SMALL, room, 2, 900,
                            style.small_edge_w)
    w = 0.0
    m = QFontMetricsF(_font(name, px))
    for line in lines:
        w = max(w, m.horizontalAdvance(line) + px * style.edge_w * 2)
    sm = QFontMetricsF(_font(small_font, spx))
    for line in small_lines:
        w = max(w, sm.horizontalAdvance(line) + spx * style.small_edge_w * 2)
    h = len(lines) * px * 1.12 + (len(small_lines) * spx * 1.3 + 6 if small_lines else 0)
    return Words(lines, px, small_lines, spx, min(w, room / ANIM_ROOM), h)


@dataclass
class Shadow:
    """(user 2026-12-20 "what about shadows for text") the words' shadow: its colour, how far down-right it falls
    and how soft its edge is, in stage pixels. Painted as the words' own shape (a few wider, fainter strokes for
    the soft edge), never a blur, so it stays light."""
    colour: Any
    distance: float
    soft: float = 0.0


@dataclass
class SmallLook:
    """(user 2026-12-22 "edit the messages and the sub messages cleanly") the sub message's own look."""
    font: str = ""  # "": the big message's
    fill: str = ""  # "": the style's
    edge: str = ""  # "": the big message's
    own: bool = False  # its own shadow, not the big message's
    shadow: Shadow | None = None


def _shadowed(p, path, width: float, shadow: "Shadow | None") -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    if shadow is None or shadow.distance <= 0 or not shadow.colour.alpha():
        return
    p.save()
    p.translate(shadow.distance, shadow.distance)
    if shadow.soft > 0:
        for k in (1.0, 0.66, 0.33):
            faint = QColor(shadow.colour)
            faint.setAlphaF(shadow.colour.alphaF() * 0.28)
            p.setPen(QPen(faint, width + shadow.soft * 2 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
    p.setPen(QPen(shadow.colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
             if width > 0 else Qt.PenStyle.NoPen)
    p.setBrush(shadow.colour)
    p.drawPath(path)
    p.restore()


def _outlined(p, text: str, font, cx: float, base: float, fill, edge, width: float,
              shadow: "Shadow | None" = None) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainterPath, QPen

    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)  # a script font's letters overlap: no holes where they join
    path.addText(0, 0, font, text)
    r = path.boundingRect()
    p.save()
    p.translate(cx - r.center().x(), base)
    _shadowed(p, path, width if edge.alpha() else 0.0, shadow)
    if width > 0 and edge.alpha():
        p.setPen(QPen(edge, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawPath(path)
    p.restore()


def draw_words(p, words: Words, style: TextStyle, font: str, fill: str, edge: str, cx: float, top: float,
               t: float = 0.0, anim: str = "none", shadow: Shadow | None = None, small: SmallLook | None = None) -> None:
    """The words centred on cx from `top`; `t` seconds into their showing, for their animation. `small`: the sub
    message's own look (None: the big message's outline and shadow, at its size)."""
    from PySide6.QtGui import QFontMetricsF

    name = font or style.font
    big = _font(name, words.px)
    m = QFontMetricsF(big)
    fill_c, edge_c = _colour(fill, style.fill), _colour(edge, style.edge)
    y = top
    for i, line in enumerate(words.lines):
        y += words.px * 1.12
        if anim == "wave":  # each letter group rises in turn: drawn per word
            parts = line.split(" ")
            x = cx - m.horizontalAdvance(line) / 2
            for k, part in enumerate(parts):
                pw = m.horizontalAdvance(part)
                lift = math.sin(t * 2 * math.pi * 1.2 - k * 0.9) * words.px * 0.08
                _outlined(p, part, big, x + pw / 2, y - words.px * 0.22 + lift, fill_c, edge_c,
                          words.px * style.edge_w, shadow)
                x += pw + m.horizontalAdvance(" ")
        else:
            _outlined(p, line, big, cx, y - words.px * 0.22, fill_c, edge_c, words.px * style.edge_w, shadow)
    if words.small:
        y += 6
        small = small or SmallLook()
        sf = _font(small.font or name, words.small_px)
        fallen = small.shadow if small.own else _smaller(shadow, words.small_px / max(1.0, words.px))
        for line in words.small:
            y += words.small_px * 1.3
            _outlined(p, line, sf, cx, y - words.small_px * 0.28, _colour(small.fill, style.small),
                      _colour(small.edge or edge, style.edge), words.small_px * style.small_edge_w, fallen)


def _smaller(shadow: Shadow | None, k: float) -> Shadow | None:
    """The message line's shadow: the same, scaled to its smaller words (at least a pixel away)."""
    if shadow is None or shadow.distance <= 0:
        return shadow
    return Shadow(shadow.colour, max(1.0, shadow.distance * k), shadow.soft * k)


def text_motion(anim: str, t: float) -> tuple[float, float, float]:
    """(scale, rotation, lift) of the words `t` seconds after they came in."""
    if t < 0:
        return 0.0, 0.0, 0.0
    if anim == "pop":
        if t < TEXT_IN_S:  # grows past its size and settles
            k = t / TEXT_IN_S
            return (1.08 * math.sin(k * math.pi / 2) if k < 0.7 else 1.08 - 0.08 * (k - 0.7) / 0.3), 0.0, 0.0
        return 1.0, 0.0, 0.0
    if anim == "bounce":
        return 1.0, 0.0, -abs(math.sin(t * math.pi * 1.6)) * PAD * 0.7
    if anim == "wiggle":
        return 1.0, 3.0 * math.sin(t * 2 * math.pi * 1.5), 0.0
    if anim == "pulse":
        return 1.0 + 0.05 * math.sin(t * 2 * math.pi), 0.0, 0.0
    return 1.0, 0.0, 0.0


def text_alpha(anim: str, t: float) -> float:
    if t < 0:
        return 0.0
    return 1.0 if anim == "pop" else min(1.0, t / 0.3)


# Scenes: moving backgrounds, our own art --------------------------------------------------------------------

def _wave(p, rect, y: float, amp: float, length: float, phase: float, colour: str) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath

    x0, x1, bottom = rect.left(), rect.right(), rect.bottom()
    path = QPainterPath(QPointF(x0, bottom))
    x = x0
    while x <= x1 + 6:
        path.lineTo(x, y + amp * math.sin((x / length) * 2 * math.pi + phase))
        x += 6
    path.lineTo(x1, bottom)
    path.closeSubpath()
    p.fillPath(path, QColor(colour))


def _gradient(p, rect, top: str, bottom: str) -> None:
    from PySide6.QtGui import QColor, QLinearGradient

    g = QLinearGradient(0, rect.top(), 0, rect.bottom())
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bottom))
    p.fillRect(rect, g)


def _leaf(p, x, y, angle, length, colour, rib=None) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath, QPen

    p.save()
    p.translate(x, y)
    p.rotate(angle)
    leaf = QPainterPath(QPointF(0, 0))
    leaf.quadTo(length * 0.5, -length * 0.28, length, length * 0.1)
    leaf.quadTo(length * 0.5, length * 0.06, 0, 0)
    p.fillPath(leaf, QColor(colour))
    if rib:
        p.setPen(QPen(QColor(rib), 2))
        p.drawLine(QPointF(0, 0), QPointF(length * 0.95, length * 0.1))
    p.restore()


def _beach(p, r, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen

    _gradient(p, r, "#7fd3f0", "#c9f0ff")
    cx, cy = r.right() - 120, r.top() + 55
    p.save()
    p.translate(cx, cy)
    p.rotate(t * 30)
    p.setPen(QPen(QColor("#ffe082"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for i in range(12):
        a = i * math.pi / 6
        p.drawLine(QPointF(math.cos(a) * 36, math.sin(a) * 36), QPointF(math.cos(a) * 50, math.sin(a) * 50))
    p.restore()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffd54f"))
    p.drawEllipse(QPointF(cx, cy), 28, 28)
    p.setBrush(QColor(255, 255, 255, 230))
    for x0, y0, s in ((90, 40, 1.0), (330, 62, 0.8)):
        x = r.left() + ((x0 + t * r.width()) % (r.width() + 160)) - 80
        for dx, dy, rad in ((0, 0, 18), (20, -8, 22), (44, 0, 18), (22, 6, 18)):
            p.drawEllipse(QPointF(x + dx * s, r.top() + y0 + dy * s), rad * s, rad * s)
    k = r.height() / 250
    _wave(p, r, r.top() + 128 * k, 4, 140, t * 2 * math.pi, "#1e88c8")
    _wave(p, r, r.top() + 150 * k, 5, 110, -t * 4 * math.pi, "#29a3dc")
    _wave(p, r, r.top() + 170 * k, 6, 90, t * 4 * math.pi, "#e9f7ff")
    _wave(p, r, r.top() + 178 * k, 5, 90, t * 4 * math.pi, "#f3d58a")
    p.fillRect(r.adjusted(0, 200 * k, 0, 0), QColor("#f0c66e"))


def _palm(p, x, base, lean, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    sway = 4 * math.sin(t * 2 * math.pi)
    top = QPointF(x + lean, base - 230)
    trunk = QPainterPath(QPointF(x - 9, base))
    trunk.quadTo(x + lean * 0.2, base - 120, top.x() - 5, top.y())
    trunk.lineTo(top.x() + 5, top.y())
    trunk.quadTo(x + lean * 0.2 + 14, base - 120, x + 9, base)
    trunk.closeSubpath()
    p.fillPath(trunk, QColor("#8a5a32"))
    p.setPen(QPen(QColor("#6b4424"), 2))
    for i in range(1, 9):
        yy, xx = base - i * 26, x + lean * (i / 9) ** 2
        p.drawLine(QPointF(xx - 7, yy), QPointF(xx + 7, yy - 3))
    for k, a in enumerate((-175, -145, -115, -80, -50, -20, 10, 35)):
        _leaf(p, top.x(), top.y(), a + sway * (1 + k * 0.15), 100 + 14 * (k % 2),
              "#3f9b3a" if k % 2 else "#2e7d32", "#1b5e20")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#5d3a1a"))
    for dx in (-6, 6, 0):
        p.drawEllipse(QPointF(top.x() + dx, top.y() + 6), 7, 7)


def _beach_edge(p, r, t) -> None:
    _palm(p, r.left() + 10, r.bottom() + 25, 25, t)
    p.save()
    p.translate(r.left() + r.right(), 0)
    p.scale(-1, 1)
    _palm(p, r.left() + 10, r.bottom() + 25, 25, t + 0.5)
    p.restore()


def _snow(p, r, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    _gradient(p, r, "#1b2a52", "#3d5a99")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#fff8d6"))
    p.drawEllipse(QPointF(r.left() + 90, r.top() + 55), 24, 24)
    p.setBrush(QColor("#1b2a52"))
    p.drawEllipse(QPointF(r.left() + 100, r.top() + 48), 22, 22)
    k = r.height() / 250
    _wave(p, r, r.top() + 175 * k, 14, 420, 0.5, "#c9d8f2")
    for x, s in ((60, 1.0), (130, 0.8), (r.width() - 130, 1.1), (r.width() - 60, 0.75)):
        x, base = r.left() + x, r.top() + 200 * k
        tree = QPainterPath()
        for j in range(3):
            w = (50 - j * 12) * s
            tree.moveTo(x - w, base - j * 30 * s - 10)
            tree.lineTo(x, base - (40 + j * 30) * s - 30 * s)
            tree.lineTo(x + w, base - j * 30 * s - 10)
            tree.closeSubpath()
        p.fillPath(tree, QColor("#1f5e46"))
    _wave(p, r, r.top() + 205 * k, 8, 300, 1.0, "#eef4ff")
    _falling(p, r, t, 70, 4, lambda i: QColor(255, 255, 255, 230), "dot")


def _snow_edge(p, r, t) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath

    cap = QPainterPath(QPointF(r.left() + 10, r.top() + 2))
    n = max(1, int((r.width() - 20) // 45))
    step = (r.width() - 20) / n
    for i in range(n):
        x = r.left() + 10 + i * step
        cap.quadTo(x + step / 2, r.top() - 16, x + step, r.top() + 2)
    cap.lineTo(r.right() - 10, r.top() + 10)
    cap.lineTo(r.left() + 10, r.top() + 10)
    p.fillPath(cap, QColor("#ffffff"))


def _falling(p, r, t, count, seed, colour, shape) -> None:
    """Bits falling through the banner: snow, leaves, confetti. Each falls one or two banner heights a loop, so the
    loop joins up."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    rnd = random.Random(seed)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(count):
        x0, y0, size, speed = rnd.uniform(0, 1), rnd.uniform(0, 1), rnd.uniform(1.5, 3.6), rnd.choice((1, 1, 2))
        y = r.top() - 20 + ((y0 + t * speed) % 1.0) * (r.height() + 40)
        x = r.left() + x0 * r.width() + (22 if shape != "dot" else 6) * math.sin((t * speed + y0) * 2 * math.pi)
        if shape == "dot":
            p.setBrush(colour(i))
            p.drawEllipse(QPointF(x, y), size, size)
            continue
        p.save()
        p.translate(x, y)
        p.rotate(360 * t * speed + i * 40)
        if shape == "leaf":
            leaf = QPainterPath(QPointF(-9, 0))
            leaf.quadTo(0, -9, 9, 0)
            leaf.quadTo(0, 9, -9, 0)
            p.fillPath(leaf, colour(i))
        else:  # confetti: a little card turning over
            p.scale(1.0, abs(math.cos((t * speed + y0) * 2 * math.pi * 2)) * 0.9 + 0.1)
            p.fillRect(QRectF(-5, -3, 10, 6), colour(i))
        p.restore()


def _canopy(p, r, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QRadialGradient

    _gradient(p, r, "#0e2a1e", "#1f4a33")
    _wave(p, r, r.top() + r.height() * 0.8, 10, 260, 0.3, "#163a28")
    rnd = random.Random(7)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(26):
        x0, y0, ph, sp = rnd.uniform(0, 1), rnd.uniform(0.15, 0.95), rnd.uniform(0, 1), rnd.choice((1, 2))
        glow = 0.5 + 0.5 * math.sin((t * sp + ph) * 2 * math.pi)
        x = r.left() + x0 * r.width() + 10 * math.sin((t + ph) * 2 * math.pi)
        y = r.top() + y0 * r.height() + 6 * math.cos((t * sp + ph) * 2 * math.pi)
        halo = QRadialGradient(QPointF(x, y), 12)
        c = QColor("#fff59d")
        c.setAlphaF(0.55 * glow)
        halo.setColorAt(0, c)
        c.setAlphaF(0)
        halo.setColorAt(1, c)
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(x, y), 12, 12)
        p.setBrush(QColor(255, 250, 200, int(120 + 135 * glow)))
        p.drawEllipse(QPointF(x, y), 2.4, 2.4)


def _canopy_edge(p, r, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    for i, x in enumerate((40, 120, r.width() - 130, r.width() - 40)):
        x = r.left() + x
        length = 70 + (i % 2) * 40
        sway = 6 * math.sin((t + i * 0.25) * 2 * math.pi)
        path = QPainterPath(QPointF(x, r.top() - 4))
        path.quadTo(x + sway, r.top() + length * 0.5, x + sway * 1.6, r.top() + length)
        p.setPen(QPen(QColor("#2e7d32"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        for k in range(1, 5):
            pt = path.pointAtPercent(k / 5)
            _leaf(p, pt.x(), pt.y(), (-40 if k % 2 else 40) + sway * 3, 20, "#4caf50" if k % 2 else "#66bb6a")
    for x, y, s in ((r.left() - 10, r.bottom() - 10, 1.0), (r.right() + 10, r.top() + 10, 0.9)):
        for k in range(5):
            _leaf(p, x, y, k * 40 - 80 + 5 * math.sin((t + k * 0.2) * 2 * math.pi), 48 * s,
                  "#43a047" if k % 2 else "#2e7d32")


def _leaves(p, r, t) -> None:
    from PySide6.QtGui import QColor

    _gradient(p, r, "#ffb36b", "#ffe0b2")
    k = r.height() / 250
    _wave(p, r, r.top() + 165 * k, 16, 380, 0.2, "#d9822b")
    _wave(p, r, r.top() + 195 * k, 12, 300, 1.4, "#b85c1f")
    colours = ("#e65100", "#f9a825", "#c62828", "#ef6c00")
    _falling(p, r, t, 18, 11, lambda i: QColor(colours[i % 4]), "leaf")


def _party(p, r, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor

    _gradient(p, r, "#3a1a6e", "#7b3fbf")
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(7):  # soft lights turning slowly
        a = t * 2 * math.pi + i * 0.9
        c = QColor(("#ff7ad9", "#7df9ff", "#ffe066")[i % 3])
        c.setAlpha(60)
        p.setBrush(c)
        p.drawEllipse(QPointF(r.left() + (i + 0.5) * r.width() / 7, r.top() + r.height() * (0.45 + 0.25 * math.sin(a))),
                      34, 34)
    colours = ("#ff4fa3", "#ffe066", "#7df9ff", "#9cff6b", "#ff9b4f")
    _falling(p, r, t, 40, 5, lambda i: QColor(colours[i % 5]), "confetti")


def _stars(p, r, t) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    _gradient(p, r, "#0b1026", "#28205a")
    rnd = random.Random(9)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(45):
        x, y, ph = rnd.uniform(0, 1), rnd.uniform(0, 0.8), rnd.uniform(0, 1)
        twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin((t + ph) * 2 * math.pi * 2))
        p.setBrush(QColor(255, 255, 255, int(255 * twinkle)))
        p.drawEllipse(QPointF(r.left() + x * r.width(), r.top() + y * r.height()), 1.8, 1.8)
    k = (t * 1.0) % 1.0  # a shooting star once a loop
    if k < 0.35:
        s = k / 0.35
        x, y = r.left() + r.width() * (0.15 + 0.6 * s), r.top() + r.height() * (0.12 + 0.25 * s)
        tail = QPainterPath(QPointF(x, y))
        tail.lineTo(x - 60, y - 25)
        tail.lineTo(x - 58, y - 21)
        tail.closeSubpath()
        c = QColor("#ffffff")
        c.setAlphaF(1 - s)
        p.fillPath(tail, c)
        p.setBrush(c)
        p.drawEllipse(QPointF(x, y), 3, 3)
    _wave(p, r, r.top() + r.height() * 0.82, 12, 340, 0.8, "#120d30")


@dataclass(frozen=True)
class Scene:
    draw: Any
    edge: Any = None  # drawn over the banner's rim (palms, vines, a snow cap)
    rim: str = "#ffffff"
    text: str = "Sunny"  # its own text style
    # (user 2026-12-21 "motion alerts are not sized properly") how far it draws past its banner (left, top, right,
    # bottom): the stage is cut to that, so the leaf's box hugs what shows
    reach: tuple[float, float, float, float] = (6, 6, 6, 6)


SCENES: dict[str, Scene] = {
    "Sunny Beach": Scene(_beach, _beach_edge, "#fff4c2", "Sunny", (70, 52, 70, 30)),
    "Snowy Pines": Scene(_snow, _snow_edge, "#e3f2fd", "Snow", (6, 12, 6, 6)),
    "Firefly Canopy": Scene(_canopy, _canopy_edge, "#d8b24c", "Canopy", (18, 38, 58, 42)),
    "Falling Leaves": Scene(_leaves, None, "#fff3e0", "Ember"),
    "Confetti Party": Scene(_party, None, "#ffe066", "Party"),
    "Starry Night": Scene(_stars, None, "#b9b4ff", "Neon"),
}
SCENE_NAMES = (("", "None"), *((n, n) for n in SCENES))
LOOP_S = 3.0  # a scene's loop


# The stage: where each part goes ----------------------------------------------------------------------------

@dataclass
class Plan:
    w: float
    h: float
    picture: tuple[float, float, float, float] | None  # x, y, w, h
    words: tuple[float, float, float]  # centre x, top, room width
    banner: tuple[float, float, float, float] | None = None
    title: tuple[float, float] | None = None  # centre x, baseline


SHADOW_MOST, SOFT_MOST = 20, 12  # Shadow Distance and Softness tops, stage pixels
SHADOW_COLOUR = "#000000a0"  # a shadow with no colour picked
EDGE_MOST = 250  # Outline Size's top, % of the style's own outline (0 = none)


def _made_shadow(colour: str, distance: float, soft: float) -> Shadow | None:
    distance = max(0.0, min(SHADOW_MOST, float(distance)))
    if distance <= 0:
        return None
    return Shadow(_colour(colour or SHADOW_COLOUR, "#000000"), distance, max(0.0, min(SOFT_MOST, float(soft))))


@dataclass
class Setup:
    """One alert's stage settings (alerts.stage_setup reads them from the plugin's settings)."""
    layout: str = "over"
    scene: str = ""
    text_style: str = ""
    text_font: str = ""
    text_fill: str = ""
    text_edge: str = ""
    text_size: float = 100.0
    text_edge_size: float = 100.0  # (user 2026-12-20 "adjust the outline size like the stroke") % of the style's
    text_shadow: str = ""  # its colour ("" = soft black)
    text_shadow_size: float = 0.0  # how far it falls, stage px (0 = no shadow)
    text_shadow_soft: float = 0.0  # how soft its edge is, stage px
    text_anim: str = "pop"
    comes: str = "fade"
    text_delay: float = 0.0
    picture_x: float = 50.0
    picture_y: float = 50.0
    text_x: float = 50.0
    text_y: float = 50.0
    text_place: str = "middle"  # (user 2026-12-21 "cant find the area to fix the location of the text") Text Over Picture: top/middle/bottom
    # The sub message (user 2026-12-22): its outline and shadow are the big message's, scaled to it, until sub_match is
    # off; then its own
    sub_font: str = ""
    sub_fill: str = ""
    sub_edge: str = ""
    sub_size: float = 100.0
    sub_match: bool = True
    sub_edge_size: float = 100.0
    sub_shadow: str = ""
    sub_shadow_size: float = 0.0
    sub_shadow_soft: float = 0.0
    extra: dict = field(default_factory=dict)

    def shadow_room(self) -> float:
        """What the shadows add beside the words (left for them when they're fitted, so they're never cut)."""
        shadows = [s for s in (self.shadow(), self.small_look().shadow) if s is not None]
        return max((2 * (s.distance + s.soft) for s in shadows), default=0.0)

    def shadow(self) -> Shadow | None:
        return _made_shadow(self.text_shadow, self.text_shadow_size, self.text_shadow_soft)

    def small_look(self) -> SmallLook:
        if self.sub_match:
            return SmallLook(self.sub_font, self.sub_fill, self.sub_edge)
        return SmallLook(self.sub_font, self.sub_fill, self.sub_edge, True,
                         _made_shadow(self.sub_shadow, self.sub_shadow_size, self.sub_shadow_soft))

    def words(self, big: str, small: str, style: TextStyle, scale: float, room: float) -> Words:
        return fit_words(big, small, style, self.text_font, scale, room, self.sub_font,
                         max(0.5, min(2.0, self.sub_size / 100)))

    def style(self) -> TextStyle:
        name = self.text_style or (SCENES[self.scene].text if self.scene in SCENES else "Sunny")
        style = TEXT_STYLES.get(name, TEXT_STYLES["Sunny"])
        k = max(0.0, min(EDGE_MOST, float(self.text_edge_size))) / 100.0
        small = k if self.sub_match else max(0.0, min(EDGE_MOST, float(self.sub_edge_size))) / 100.0
        if k == 1.0 and small == 1.0 and style.small_edge_w == style.edge_w:
            return style
        return replace(style, edge_w=style.edge_w * k, small_edge_w=style.edge_w * small)


def _fit_picture(pw: float, ph: float, most_w: float, most_h: float) -> tuple[float, float]:
    if pw <= 0 or ph <= 0:
        return 0.0, 0.0
    k = min(1.0, most_w / pw, most_h / ph)
    return pw * k, ph * k


def plan(setup: Setup, picture: tuple[float, float] | None, big: str, small: str, title: str = "") -> tuple[Plan, Words]:
    """Where the picture, words and scene go, in a box that holds them all and no more."""
    made, words = _plan(setup, picture, big, small, title)
    return (made if made.banner else _hugged(setup, made, words)), words


GROWS = {"pop": 1.08, "pulse": 1.05}  # how far past their size an animation takes the words (text_motion)
INSIDE_LEAST = 0.42  # Text Over Picture: words come down to this share of their size to stay inside the picture


def _hugged(setup: Setup, made: Plan, words: Words) -> Plan:
    """(user 2026-12-22 "make sure this adjusted to the image, gif, video that is added so that I don't have to
    manually unlink and adjust it myself") the plan cut to what shows: the picture right to its edges, and the words
    with room for their shadow and to bounce, grow and wiggle in. It was always STAGE_W wide."""
    boxes = []
    if made.picture:
        x, y, w, h = made.picture
        x, y = round(x), round(y)  # on whole pixels, so it's drawn as sharp as it is
        made = replace(made, picture=(x, y, w, h))
        boxes.append((x, y, x + w, y + h))
    if words.lines or words.small:
        cx, top, _room = made.words
        half = (words.w * GROWS.get(setup.text_anim, 1.0) + setup.shadow_room()) / 2 + PAD / 3
        boxes.append((cx - half, top - PAD, cx + half, top + words.h + PAD))
    if not boxes:
        return made
    left, top = math.floor(min(b[0] for b in boxes)), math.floor(min(b[1] for b in boxes))
    right, bottom = math.ceil(max(b[2] for b in boxes)), math.ceil(max(b[3] for b in boxes))
    return _moved(made, (left, top), right - left, bottom - top)


def _plan(setup: Setup, picture: tuple[float, float] | None, big: str, small: str, title: str) -> tuple[Plan, Words]:
    style = setup.style()
    scale = max(0.5, min(2.0, setup.text_size / 100))
    pw, ph = picture or (0.0, 0.0)
    scene = setup.scene in SCENES
    if scene:
        bx, by, bw, bh = BANNER
        inner = (bx + 26, by + 34, bw - 52, bh - 52)
        made, words = _inside(setup, inner, (pw, ph), big, small, style, scale, STAGE_W, SCENE_H, BANNER,
                              (bx + bw / 2, by + 8) if title else None)
        left, top, right, bottom = SCENES[setup.scene].reach
        top = max(top, TITLE_ROOM if title else 0)
        return _moved(made, top_left=(bx - left, by - top), w=bw + left + right, h=top + bh + bottom), words
    room = STAGE_W - 2 * PAD
    layout = setup.layout if picture else "over"
    if layout == "left" and picture:
        pw, ph = _fit_picture(pw, ph, room - 300 - GAP, 1080)
        words = setup.words(big, small, style, scale, room - pw - GAP - setup.shadow_room())
        h = max(ph, words.h) + 2 * PAD
        text_cx = PAD + pw + GAP + (room - pw - GAP) / 2
        return Plan(STAGE_W, h, (PAD, (h - ph) / 2, pw, ph), (text_cx, (h - words.h) / 2, room - pw - GAP)), words
    pw, ph = _fit_picture(pw, ph, room, 1080)
    words = setup.words(big, small, style, scale, room - setup.shadow_room())
    if layout == "over" and ph and words.lines:  # a little too wide for the picture: made to fit it, not past its sides
        inside = pw - setup.shadow_room() - PAD
        if words.w / ANIM_ROOM > inside > 40:
            snug = setup.words(big, small, style, scale, inside)
            if snug.px >= words.px * INSIDE_LEAST and not any("\u2026" in line for line in (*snug.lines, *snug.small)):
                words = snug
    if layout == "above":
        h = PAD + ph + (GAP if ph else 0) + words.h + PAD
        return Plan(STAGE_W, h, ((STAGE_W - pw) / 2, PAD, pw, ph) if ph else None,
                    (STAGE_W / 2, PAD + ph + (GAP if ph else 0), room)), words
    if layout == "below":
        h = PAD + words.h + (GAP if ph else 0) + ph + PAD
        return Plan(STAGE_W, h, ((STAGE_W - pw) / 2, PAD + words.h + GAP, pw, ph) if ph else None,
                    (STAGE_W / 2, PAD, room)), words
    if layout == "manual":
        h = max(ph, words.h) + min(ph, words.h) + 2 * PAD + GAP
        px = PAD + (room - pw) * setup.picture_x / 100
        py = PAD + (h - 2 * PAD - ph) * setup.picture_y / 100
        tx = PAD + words.w / 2 + (room - words.w) * setup.text_x / 100
        ty = PAD + (h - 2 * PAD - words.h) * setup.text_y / 100
        return Plan(STAGE_W, h, (px, py, pw, ph) if ph else None, (tx, ty, room)), words
    h = max(ph, words.h + 2 * PAD)  # words at the top or bottom sit inside the picture
    return Plan(STAGE_W, h, ((STAGE_W - pw) / 2, (h - ph) / 2, pw, ph) if ph else None,
                (STAGE_W / 2, _placed(setup, PAD, h - 2 * PAD, words.h), room)), words


def _placed(setup: Setup, top: float, room: float, tall: float) -> float:
    """The words' top in `room` from `top`: Text Over Picture's Words At (top, middle or bottom)."""
    if setup.text_place == "top":
        return top
    if setup.text_place == "bottom":
        return top + room - tall
    return top + (room - tall) / 2


TITLE_ROOM = 48  # above a scene's banner for its title (Pacifico's tall letters)


def _moved(made: Plan, top_left: tuple[float, float], w: float, h: float) -> Plan:
    """The plan cut to the box (w x h) whose corner is `top_left`: every part moved with it."""
    dx, dy = top_left
    pic = made.picture
    return Plan(w, h, (pic[0] - dx, pic[1] - dy, pic[2], pic[3]) if pic else None,
                (made.words[0] - dx, made.words[1] - dy, made.words[2]),
                (made.banner[0] - dx, made.banner[1] - dy, made.banner[2], made.banner[3]) if made.banner else None,
                (made.title[0] - dx, made.title[1] - dy) if made.title else None)


def _inside(setup, inner, pic, big, small, style, scale, w, h, banner, title) -> tuple[Plan, Words]:
    """The picture and words inside a scene's banner."""
    ix, iy, iw, ih = inner
    pw, ph = pic
    layout = setup.layout if ph else "over"
    if layout == "left" and ph:
        pw, ph = _fit_picture(pw, ph, iw * 0.4, ih)
        words = setup.words(big, small, style, scale, iw - pw - GAP - setup.shadow_room())
        while words.h > ih and words.px > LEAST_BIG:
            scale *= 0.9
            words = setup.words(big, small, style, scale, iw - pw - GAP - setup.shadow_room())
        cx = ix + pw + GAP + (iw - pw - GAP) / 2
        return Plan(w, h, (ix, iy + (ih - ph) / 2, pw, ph), (cx, iy + (ih - words.h) / 2, iw - pw - GAP), banner,
                    title), words
    words = setup.words(big, small, style, scale, iw - setup.shadow_room())
    if layout in ("above", "below", "manual") and ph:
        while words.h > ih * 0.5 and words.px > LEAST_BIG:
            scale *= 0.9
            words = setup.words(big, small, style, scale, iw - setup.shadow_room())
        pw, ph = _fit_picture(pw, ph, iw, ih - words.h - GAP)
        if layout == "manual":
            px = ix + (iw - pw) * setup.picture_x / 100
            py = iy + (ih - ph) * setup.picture_y / 100
            tx = ix + words.w / 2 + (iw - words.w) * setup.text_x / 100
            ty = iy + (ih - words.h) * setup.text_y / 100
            return Plan(w, h, (px, py, pw, ph), (tx, ty, iw), banner, title), words
        top = iy + (ih - ph - GAP - words.h) / 2
        if layout == "above":
            return Plan(w, h, (ix + (iw - pw) / 2, top, pw, ph), (ix + iw / 2, top + ph + GAP, iw), banner,
                        title), words
        return Plan(w, h, (ix + (iw - pw) / 2, top + words.h + GAP, pw, ph), (ix + iw / 2, top, iw), banner,
                    title), words
    while words.h > ih and words.px > LEAST_BIG:
        scale *= 0.9
        words = setup.words(big, small, style, scale, iw - setup.shadow_room())
    if ph:
        pw, ph = _fit_picture(pw, ph, iw, ih)
    return Plan(w, h, (ix + (iw - pw) / 2, iy + (ih - ph) / 2, pw, ph) if ph else None,
                (ix + iw / 2, _placed(setup, iy, ih, words.h) if ph else iy + (ih - words.h) / 2, iw), banner,
                title), words


# Drawing ---------------------------------------------------------------------------------------------------

def moving(setup: Setup, has_moving_picture: bool, gone: float, lasts: float) -> bool:
    """Does the stage change at `gone` seconds? (False: the frame before still stands.)"""
    if setup.scene in SCENES or has_moving_picture or setup.text_anim in ("bounce", "wiggle", "pulse", "wave"):
        return True
    settle = setup.text_delay + max(TEXT_IN_S, 0.3)
    return gone < max(IN_S, settle) + 0.05 or gone > lasts - OUT_S - 0.05


def paint(setup: Setup, plan_words: tuple[Plan, Words], picture, big: str, small: str, title: str, gone: float,
          lasts: float, detail: float = 1.0):
    """The stage `gone` seconds into an alert that lasts `lasts` seconds, as a QImage (painted.canvas). `picture`:
    premultiplied BGRA pixels (the GIF's frame, the video's picture) or None."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainterPath, QPen

    from sprigcast.core import painted

    the_plan, words = plan_words
    image, p = painted.canvas(the_plan.w, the_plan.h, detail)
    p.setClipRect(QRectF(0, 0, the_plan.w, the_plan.h))  # nothing outside the box, ever
    # The whole alert comes in and goes out
    k_in = min(1.0, gone / IN_S) if setup.comes != "none" else 1.0
    k_out = min(1.0, max(0.0, (lasts - gone) / OUT_S)) if setup.comes != "none" else 1.0
    k = max(0.0, min(k_in, k_out))
    ease = 1 - (1 - k) ** 3
    p.setOpacity(ease if setup.comes != "none" else 1.0)
    cx, cy = the_plan.w / 2, the_plan.h / 2
    if setup.comes == "zoom":
        s = 0.85 + 0.15 * ease
        p.translate(cx, cy)
        p.scale(s, s)
        p.translate(-cx, -cy)
    elif setup.comes == "slide":
        p.translate(0, (1 - ease) * the_plan.h * 0.18)
    loop = (gone % LOOP_S) / LOOP_S
    scene = SCENES.get(setup.scene)
    if scene is not None and the_plan.banner is not None:
        bx, by, bw, bh = the_plan.banner
        rect = QRectF(bx, by, bw, bh)
        shape = QPainterPath()
        shape.addRoundedRect(rect, 22, 22)
        p.save()
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        scene.draw(p, rect, loop)
        p.restore()
        p.setPen(QPen(_colour("", scene.rim), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
        if scene.edge is not None:
            scene.edge(p, rect, loop)
    if picture is not None and the_plan.picture is not None:
        x, y, w, h = the_plan.picture
        ph, pw = picture.shape[:2]
        data = picture if picture.flags["C_CONTIGUOUS"] else picture.copy()
        shown = QImage(data.data, pw, ph, pw * 4, QImage.Format.Format_ARGB32_Premultiplied)
        p.drawImage(QRectF(x, y, w, h), shown)
    style = setup.style()
    if title and the_plan.title is not None:
        bob = 3 * math.sin(loop * 2 * math.pi * 2)
        tfont = _font("Pacifico", TITLE_PX, 400)
        _fit_title = _fit(title, "Pacifico", TITLE_PX, 22, (the_plan.banner[2] if the_plan.banner else STAGE_W) * 0.8,
                          1, 400, 0.24)
        tfont = _font("Pacifico", _fit_title[1], 400)
        _outlined(p, _fit_title[0][0] if _fit_title[0] else title, tfont, the_plan.title[0],
                  the_plan.title[1] + bob * 0.5, _colour("", style.title), _colour("", style.title_edge),
                  _fit_title[1] * 0.24)
    t_words = gone - setup.text_delay
    alpha = text_alpha(setup.text_anim, t_words)
    if alpha > 0:
        tx, top, _room = the_plan.words
        scale, turn, lift = text_motion(setup.text_anim, t_words)
        mid = top + words.h / 2
        p.save()
        p.setOpacity(p.opacity() * alpha)
        p.translate(tx, mid + lift)
        p.rotate(turn)
        p.scale(scale, scale)
        p.translate(-tx, -mid)
        draw_words(p, words, style, setup.text_font, setup.text_fill, setup.text_edge, tx, top, t_words,
                   setup.text_anim, shadow=setup.shadow(), small=setup.small_look())
        p.restore()
    p.end()
    return image
