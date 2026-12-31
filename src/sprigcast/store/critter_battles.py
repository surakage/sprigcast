"""Critter Battles: viewer against viewer, up to three critters a side (one or two fight too), on a small battle screen.

Add Critter Battles (+ → Plugins → Critter Battles): it gets a sprig of its own, a 960 x 450 battle screen in the
middle of your bloom. Move or resize it like anything else. It shows only while a battle is on.

While you're live a viewer challenges another in chat, the other accepts, and their teams fight it out turn by turn
(user 2026-12-26, plan "Team battles: three critters a side"). Chat:
    !battle @name        challenge them: they have Accept Time (30 s) to type !accept
    !accept              take a challenge
    1, 2, 3 or 4         in a battle: your critter's move this turn (it picks its own when you don't)
    !battle              your team and how each of them is
    !team a, b, c        pick your team (the partner always leads)
A team is the viewer's partner (Starter Critters, Chat Walkers) and then their highest-level caught critters, three
at most. Answers go to the chats of the viewers they're about (Twitch, YouTube or Kick), nowhere else, so
YouTube's daily limit isn't spent on others' battles. A knocked-out critter turns to dust and blows away; the next one runs in. One battle at a time, a short
line waits behind it.

What a battle costs stays on each critter (sprigcast/critter_items.py): hurt critters heal over time, not all at
once, and a status effect (Singed, Chilled...) carries on into Chat Walkers fights and Critter Catch. The winner's
lead earns experience and the viewer earns Win Points (Chat Bot points, for the shop); the losing side gains nothing.
Bits never change a result.

The place behind it is a plain sky and meadow (user 2026-12-26 "use the basic background") whose colours follow
your computer's clock: spring, summer, fall or winter, and dawn, day, dusk or night. The battle opens out of a swirl
and closes back into one.

Light: everything is a kept picture the engine moves (no picture painted in Python while it plays); the place, the
plates and the words are made once and only made again when they change. With no battle on it draws nothing.

Apps: {"do": "battles.test"} (a made-up battle, even off air, to see how it looks), {"do": "battles.get"}.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import random
import time
import weakref
from typing import Any

import numpy as np

from sprigcast import (
    community,
    critter_move_fx,
    critter_rig,
    critter_types,
    partners,
    team_battle,
    walker_battle,
    walker_chat,
    walker_fight,
)
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.community import number
from sprigcast.control.native import register_action
from sprigcast.core import drawn, painted
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import live_for_viewers

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_battles", "name": "Critter Battles", "version": 10, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "works_with": "Twitch, YouTube and Kick chat, TikTok chat through TikFinity; Chat Walkers' Starter Critters",
          "needs": ("Starter Critters (Chat Walkers), so viewers have a team",
                    "Chat Bot Points, for Win Points (optional)"),
          "about": "Viewers battle each other in chat with up to three critters each, on a small battle screen.",
          "new": "Where chat plays is four cards with each place's logo. "
                 "Before: four plain rows, and Chat Replies sat alone under More."}

KIND = "critter_battles"
CHAT_READERS.add(KIND)
W, H = 960, 450
GROUND = 0.75  # the line the critters stand on, a share of the height
STANDS = (0.276, 0.724)  # left and right critter, a share of the width
SIDE = 150  # a critter's size on screen
KEPT_SIDE = 120  # ...and the size its moves are kept at, drawn GROW times bigger (six critters' moves at 150 hold
GROW = SIDE / KEPT_SIDE  # about 50 MB, at 120 about 32 MB; the engine grows them as it draws)
FPS = 30
OPEN_S = 0.9  # the swirl opening, and closing
RUN_S = 0.9  # a critter running in from its edge
NUMBER_S = 0.8  # a blow's number rising and fading
PLATE = (330, 84)
_TEST: list[bool] = []
_ON: weakref.WeakSet = weakref.WeakSet()  # the Critter Battles leaves on air (battles.test needs one)


def _rig_name(num: int) -> str:
    return partners.name_of(num, False).lower()


_SYNC: list[bool] = []  # (while set: strips painted now, for a picture drawn once: Dew 12-27, a sample showed no critters)


def _strip(num: int, glimmer: bool, right: bool, action: str):
    get = critter_rig.ready if drawn.wanted() and not _SYNC else critter_rig.strip
    try:
        return get(_rig_name(num), glimmer, KEPT_SIDE, right, action)
    except Exception:  # noqa: BLE001 (no drawing for it: nothing shown, the battle goes on)
        return None


# Pictures, made once and kept ------------------------------------------------------------------------------------

_KEPT: dict[tuple, Any] = {}
KEEP_BYTES = 4_000_000  # the plates, words and numbers made lately (the oldest go first)


def _kept(key: tuple, make):
    got = _KEPT.get(key)
    if got is None:
        got = _KEPT[key] = make()
        while len(_KEPT) > 1 and sum(_bytes(v) for v in _KEPT.values()) > KEEP_BYTES:
            _KEPT.pop(next(iter(_KEPT)))
    return got


def _bytes(img) -> int:
    return img.sizeInBytes() if hasattr(img, "sizeInBytes") else 0


def _font(px: int, bold: bool = False):
    from PySide6.QtGui import QFont

    f = QFont()
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def _image(w: int, h: int):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    img = QImage(max(1, w), max(1, h), QImage.Format.Format_RGBA8888_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    return img


def _painter(img):
    from PySide6.QtGui import QPainter

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    return p


# (user 2026-12-26: "use the basic but still have it change from night to day, spring summer fall and winter",
# "just basic") the same plain sky, hills and meadow; only its colours follow this computer's clock.
# Sky top, sky low, sun or moon, stars
SKIES = {"dawn": ("#9aa6d6", "#f6d2b4", "#ffe3a8", False), "day": ("#bfe3ea", "#e6f1d2", "#fff6d8", False),
         "dusk": ("#7a77b0", "#f2b08e", "#ffb36b", False), "night": ("#1c2547", "#3a4677", "#eef0ff", True)}
# Hills, meadow, ground low (at day; dawn, dusk and night darken them)
LANDS = {"spring": ("#b8e2a8", "#aedc8a", "#7cbb6a"), "summer": ("#7fb87c", "#84bf6c", "#55924f"),
         "fall": ("#d2b27a", "#c9b46e", "#9c8a4e"), "winter": ("#dfe8ef", "#eef3f7", "#c9d6e1")}
SHADE = {"dawn": 0.9, "day": 1.0, "dusk": 0.78, "night": 0.45}


def look_now(now=None) -> tuple[str, str]:
    """(season, time of day) by this computer's clock: winter Dec-Feb, spring Mar-May, summer Jun-Aug, fall Sep-Nov;
    dawn 5-8, day 8-17, dusk 17-20, night 20-5."""
    import datetime

    now = now or datetime.datetime.now()  # noqa: DTZ005 (the streamer's own clock, on purpose)
    season = ("winter", "spring", "summer", "fall")[now.month % 12 // 3]
    hour = now.hour
    time_of_day = "dawn" if 5 <= hour < 8 else "day" if hour < 17 and hour >= 8 else "dusk" if 17 <= hour < 20 else "night"
    return season, time_of_day


def _backdrop(look: tuple[str, str] | None = None) -> tuple[str, Any]:
    """The place, painted once a look and kept: its key changes only with the season or the time of day."""
    season, when = look or look_now()
    return f"battle-back:{season}:{when}", _kept(("back", season, when), lambda: _plain_back(season, when))


def _shaded(colour: str, k: float, alpha: int = 255):
    from PySide6.QtGui import QColor

    c = QColor(colour)
    blue = 1.0 if k >= 1 else 1.0 + (1 - k) * 0.35  # (a night meadow goes blue, not grey)
    return QColor(int(c.red() * k), int(c.green() * k), min(255, int(c.blue() * k * blue)), alpha)


def _plain_back(season: str = "summer", when: str = "day"):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient

    top, low, light, stars = SKIES.get(when, SKIES["day"])
    hills, meadow, ground = LANDS.get(season, LANDS["summer"])
    k = SHADE.get(when, 1.0)
    img = _image(W, H)
    p = _painter(img)
    g = QLinearGradient(0, 0, 0, 262)
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(low))
    p.fillRect(QRectF(0, 0, W, 262), g)
    p.setPen(Qt.PenStyle.NoPen)
    if stars:
        rnd = random.Random(7)
        for _ in range(60):
            p.setBrush(QColor(255, 255, 255, rnd.randint(90, 220)))
            p.drawEllipse(QPointF(rnd.uniform(0, W), rnd.uniform(0, 220)), 1.3, 1.3)
    sky_y = {"dawn": 205, "day": 70, "dusk": 200, "night": 70}.get(when, 70)
    p.setBrush(QColor(light))
    p.drawEllipse(QPointF(W * 0.5, sky_y), 26, 26)
    if when == "night":  # (a moon: a bite out of it in the sky's colour)
        p.setBrush(QColor(top))
        p.drawEllipse(QPointF(W * 0.5 + 11, sky_y - 7), 22, 22)
    for cx, cy, r in ((150, 262, 120), (430, 268, 170), (760, 258, 150)):
        p.setBrush(_shaded(hills, k, 170))
        p.drawEllipse(QPointF(cx, cy + 60), r, 70)
    g = QLinearGradient(0, 262, 0, H)
    g.setColorAt(0, _shaded(meadow, k))
    g.setColorAt(1, _shaded(ground, k))
    p.fillRect(QRectF(0, 262, W, H - 262), g)
    for share in STANDS:
        p.setBrush(QColor(30, 50, 40, 70))
        p.drawEllipse(QPointF(W * share, H * GROUND + 2), 92, 20)
    p.end()
    return img


def _type_icon(kind: str, size: int):
    def make():
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor
        from PySide6.QtSvg import QSvgRenderer

        img = _image(size, size)
        p = _painter(img)
        try:
            QSvgRenderer(str(critter_types.icon(kind))).render(p, QRectF(0, 0, size, size))
        except Exception:  # noqa: BLE001 (no icon: a dot in the type's colour)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(critter_types.COLORS.get(kind, "#9aa59f")))
            p.drawEllipse(QRectF(0, 0, size, size))
        p.end()
        return img

    return _kept(("type", kind, size), make)


def _plate(viewer: str, critter: str, level: int, kinds: str, dots: tuple[str, ...]):
    """A side's name plate, all but its Health bar and numbers: the viewer, their team's three dots (gold: fighting,
    green: standing, grey: out), the critter, its level and type badges."""
    def make():
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFontMetricsF

        pw, ph = PLATE
        img = _image(pw, ph)
        p = _painter(img)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(18, 26, 24, 225))
        p.drawRoundedRect(QRectF(0, 0, pw, ph), 12, 12)
        p.setFont(_font(13))
        p.setPen(QColor("#9fb3aa"))
        fm = QFontMetricsF(p.font())
        p.drawText(QRectF(14, 6, 230, 18), int(Qt.AlignmentFlag.AlignLeft), fm.elidedText(viewer, Qt.TextElideMode.ElideRight, 230))
        tones = {"now": "#ffd76a", "up": "#8fd3a8", "out": "#3a4743"}
        for k, dot in enumerate(dots):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(tones[dot]))
            p.drawEllipse(QPointF(pw - 22 - (len(dots) - 1 - k) * 18, 15), 6, 6)
        kinds_ = critter_types.types_of(kinds)
        room = pw - 14 - 14 - 26 * len(kinds_) - 30 - 52
        p.setFont(_font(19, True))
        fm = QFontMetricsF(p.font())
        name = fm.elidedText(critter, Qt.TextElideMode.ElideRight, room)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(14, 24, room, 26), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), name)
        p.setFont(_font(14))
        p.setPen(QColor("#cfe0d8"))
        p.drawText(QRectF(14 + fm.horizontalAdvance(name) + 8, 24, 52, 26),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), f"Lv {level}")
        p.end()
        tx = pw - 14
        for kind in reversed(kinds_):
            tx -= 24
            q = _painter(img)
            q.drawImage(QRectF(tx, 26, 22, 22), _type_icon(kind, 44))
            q.end()
            tx -= 2
        return img

    return _kept(("plate", viewer, critter, level, kinds, dots), make)


def _text(text: str, px: int, colour: str, bold: bool = True, outline: bool = False, wide: int = 0):
    def make():
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QFontMetricsF

        f = _font(px, bold)
        fm = QFontMetricsF(f)
        shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, wide) if wide else text
        w, h = int(fm.horizontalAdvance(shown) + 8), int(fm.height() + 6)
        img = _image(w, h)
        p = _painter(img)
        p.setFont(f)
        r = QRectF(0, 0, w, h)
        if outline:
            p.setPen(QColor(20, 30, 28))
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                p.drawText(r.translated(dx, dy), int(Qt.AlignmentFlag.AlignCenter), shown)
        p.setPen(QColor(colour))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), shown)
        p.end()
        return img

    return _kept(("text", text, px, colour, bold, outline, wide), make)


def _words(top: str, low: str):
    """The box along the bottom: what just happened, and under it what comes next."""
    def make():
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QFontMetricsF

        w, h = W - 40, 68
        img = _image(w, h)
        p = _painter(img)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(18, 26, 24, 232))
        p.drawRoundedRect(QRectF(0, 0, w, h), 12, 12)
        for text, px, bold, colour, y, tall in ((top, 20, True, "#ffffff", 6, 30), (low, 17, False, "#cfe0d8", 34, 28)):
            if not text:
                continue
            p.setFont(_font(px, bold))
            p.setPen(QColor(colour))
            shown = QFontMetricsF(p.font()).elidedText(text, Qt.TextElideMode.ElideRight, w - 36)
            p.drawText(QRectF(18, y, w - 36, tall), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)
        p.end()
        return img

    return _kept(("words", top, low), make)


SWIRL_TONES = ("#8fd3a8", "#ffd76a", "#bfe3ea", "#f48fb1")


def _arc(tone: str):
    """One stroke of the swirl: a 70° arc, turned and grown as the battle opens or closes."""
    def make():
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QPen

        img = _image(256, 256)
        p = _painter(img)
        pen = QPen(QColor(tone), 12)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(QRectF(8, 8, 240, 240), 0, 70 * 16)
        p.end()
        return img

    return _kept(("arc", tone), make)


# What's on screen when -------------------------------------------------------------------------------------------


def _name(f: dict) -> str:
    return partners.name_of(f["num"], f.get("num_glimmer", False))


def _side_of(battle: team_battle.Battle, viewer: str) -> int:
    return 0 if viewer == battle.a else 1


def _last_in(battle: team_battle.Battle, viewer: str, t: float) -> tuple[float, int]:
    """When this side's critter on screen ran in, and which of its team it is."""
    got = (0.0, 0)
    for at, who, slot in battle.swaps:
        if who == viewer and at <= t:
            got = (at, slot)
    return got


def lines_at(battle: team_battle.Battle, t: float) -> tuple[str, str]:
    """The words box t seconds in."""
    a, b = battle.names.get(battle.a, "?"), battle.names.get(battle.b, "?")
    if battle.winner:
        lead, who = battle.teams[battle.winner][0], battle.names.get(battle.winner, "?")
        paid = battle.paid or {}
        low = f"{_name(lead)} earns {paid['xp']} XP" if paid.get("xp") else f"{_name(lead)} earns experience"
        low += f" and {who} earns {paid['points']} points." if paid.get("points") else "."
        return f"{who} wins!", low
    bout = battle.bout
    if bout is None:
        return f"{a} vs {b}!", ""
    fighters = bout["fighters"]
    blows = [blow for blow in bout["blows"] if 0 <= blow[0] and _starts(blow) <= t]  # (a move's words as it starts)
    for viewer in (battle.a, battle.b):
        at, slot = _last_in(battle, viewer, t)
        if slot and (t < bout["opened"] or t - at < RUN_S + 1.0) and not any(blow[0] >= at for blow in blows):
            gone, sent = battle.teams[viewer][slot - 1], battle.teams[viewer][slot]
            return f"{_name(gone)} is out!", f"{battle.names.get(viewer, '?')} sends in {_name(sent)}."
    if not blows and t < bout["opened"]:
        return f"{a} vs {b}!", "Type 1 to 4 to pick your critter's move."
    if bout["loser"] and bout["end"] is not None and t >= bout["end"]:
        return f"{_name(fighters[bout['loser']])} is knocked out!", ""
    left = walker_battle.waiting(bout, t)
    pick = f"Pick a move: type 1 to 4 ({math.ceil(left)} s)" if left > 0 else ""
    if not blows:
        return "Pick your moves!", pick
    at, key, how, move, amount, *more = blows[-1]
    f = fighters.get(key)
    if f is None:
        return "", pick
    if how == "status":  # [at, who, "status", effect, Health lost, word]
        word = more[0] if more else move
        if amount:
            return f"{_name(f)} is hurt by being {move}!", pick
        return f"{_name(f)}: {word}", pick
    if how == "miss":
        return f"{_name(f)} used {move}, but missed!", pick
    return f"{_name(f)} used {move}!", pick


def _starts(blow: list) -> float:
    """When a blow's move starts: a strike flies for critter_move_fx.lands() seconds before it lands at blow[0]
    (Dew, build 6: the jet flew while the words still named the critter before)."""
    at, _key, how, move = blow[:4]
    if how in ("hit", "miss") and move and at < walker_battle.FAR:
        return at - critter_move_fx.lands(move)
    return at


def _blow_on(bout: dict, key: str, how: str) -> str:
    """Who a blow lands on: a "hit" or "miss" is kept under who threw it, a "help" or "status" under who it's on."""
    if how in ("help", "status"):
        return key
    return bout["b"] if key == bout["a"] else bout["a"]


def open_at(battle: team_battle.Battle, t: float) -> float:
    """0..1: how far the swirl has opened (it opens at the start, closes at the end)."""
    k = min(1.0, max(0.0, t / OPEN_S))
    if battle.winner and battle.done_at is not None:
        k = min(k, max(0.0, (battle.done_at + team_battle.OUTRO_S - 0.1 - t) / OPEN_S))
    return k


def draw(battle: team_battle.Battle, now: float) -> drawn.Drawn:
    t = team_battle.t_of(battle, now)
    d = drawn.Drawn(W, H)
    k = open_at(battle, t)
    if k <= 0:
        return d
    e = k * k * (3 - 2 * k)
    spin = -1 if battle.winner else 1
    d.save()
    d.translate(W / 2, H / 2)
    if e < 1:  # (grown from the middle, not turned: a turned box shows its corners)
        d.scale(0.35 + 0.65 * e, 0.35 + 0.65 * e)
        d.opacity(min(1.0, e * 1.6))
    d.translate(-W / 2, -H / 2)
    _scene(d, battle, t, now)
    d.restore()
    if e < 1:
        _swirl(d, e, k, spin)
    return d


def _swirl(d, e: float, k: float, spin: float) -> None:
    far = math.hypot(W, H) / 2
    rad = max(8.0, far * e * 1.05 * (0.35 + 0.65 * e))
    for i, tone in enumerate(SWIRL_TONES):
        arc = _arc(tone)
        for ring, see in ((1.0, 1.0), (0.72, 0.6), (1.25, 0.45)):
            rr = rad * ring
            d.save()
            d.translate(W / 2, H / 2)
            d.rotate(-(i * 90 + spin * (e * 620 + ring * 70)))
            d.opacity(min(1.0, 2.2 * (1 - e)) * see * min(1.0, k * 8))
            d.image(f"battle-arc:{tone}", arc, -rr, -rr, rr * 2, rr * 2)
            d.restore()


def _scene(d, battle: team_battle.Battle, t: float, now: float) -> None:
    key, back = _backdrop()
    d.image(key, back, 0, 0, W, H)
    bout = battle.bout
    floor = H * GROUND
    xs = [W * STANDS[0], W * STANDS[1]]
    reach = (xs[1] - xs[0]) / SIDE
    for viewer in (battle.a, battle.b):
        side = _side_of(battle, viewer)
        _critter(d, battle, viewer, side, xs, reach, floor, t, now)
    if bout is not None:
        _fx(d, bout, battle, xs, floor, t)
    for viewer in (battle.a, battle.b):
        _plate_of(d, battle, viewer, t)
    top, low = lines_at(battle, t)
    d.image(f"battle-words:{top}:{low}", _words(top, low), 20, H - 84, W - 40, 68)


def _critter(d, battle, viewer: str, side: int, xs, reach: float, floor: float, t: float, now: float) -> None:
    at, slot = _last_in(battle, viewer, t)
    f = battle.teams[viewer][slot]
    bout = battle.bout
    key = f"{viewer}#{slot}"
    right = side == 0
    way = 1 if right else -1
    x = xs[side]
    if battle.winner:
        if viewer != battle.winner:
            return
        _put(d, f, right, "cheer", now * 8 % 16, x, floor)
        return
    if bout is None or key not in bout["fighters"]:
        return
    run = (t - at - (0.9 if slot == 0 else 0.0)) / RUN_S
    if run < 0 and (slot or t < 0.9):
        return
    if run < 1:
        start = -120 if right else W + 120
        _put(d, f, right, "run", now * 12 % 16, start + (x - start) * max(0.0, run), floor)
        return
    if bout["loser"] == key:
        gone = walker_fight.dust_at(bout, t)
        if gone is not None:
            _dust(d, f, right, x, floor, gone)
            return
    act = walker_fight.moves(key, bout, t, now, reach)
    _put(d, f, right != act["flip"], act["do"], act["frame"], x + way * act["dx"] * SIDE, floor,
         act["lift"] * SIDE, act["thin"])
    if bout["loser"] and t > bout["blows"][-1][0] - 2 * walker_fight.CHARGE_S:
        _strip(f["num"], f.get("num_glimmer", False), right, "dust")  # (made while it fights, so it's there in time)


def _put(d, f: dict, right: bool, action: str, at: float, x: float, floor: float, lift: float = 0.0,
         thin: float = 1.0) -> None:
    glimmer = f.get("num_glimmer", False)
    made = _strip(f["num"], glimmer, right, action)
    if made is None and action != "idle":
        made, at = _strip(f["num"], glimmer, right, "idle"), 0.0
    if made is None:
        return
    frame = made.at(at)
    far = max(0.45, 1 - lift / (SIDE * 1.6))
    wide, high = made.half * GROW * 2.1 * far, SIDE * 0.11 * far
    d.save()
    d.opacity(0.30 * far)
    d.image("battle-shadow", drawn.disc((0, 0, 0, 255), 64), x - wide / 2, floor - high * 0.55, wide, high)
    d.restore()
    d.image(made.key, made.image, x - made.ax * thin * GROW, floor - lift - made.ay * GROW, made.w * thin * GROW,
            made.h * GROW, src=made.crop(frame))


def _dust(d, f: dict, right: bool, x: float, floor: float, gone: float) -> None:
    """(user 2026-12-22: a defeated critter dissolves into dust that blows off screen)"""
    made = _strip(f["num"], f.get("num_glimmer", False), right, "dust")
    if made is None or gone >= 1:
        return
    grow = made.grow * GROW  # (critter_rig keeps dust small itself, and says how much bigger it's drawn)
    d.image(made.key, made.image, x - made.ax * grow, floor - made.ay * grow, made.w * grow, made.h * grow,
            src=made.crop(min(made.frames - 1, int(gone * made.frames))))


def _fx(d, bout: dict, battle, xs, floor: float, t: float) -> None:
    """Each move's own animation (critter_move_fx), the blows' numbers and the status words."""
    where = {bout["a"]: xs[0], bout["b"]: xs[1]}
    blows = bout["blows"]
    moves = [_starts(blow) for blow in blows if blow[2] in ("hit", "miss", "help") and blow[3]]
    for blow in blows:
        at, key, how, move, amount, *more = blow
        if _starts(blow) > t or at < 0 or at >= walker_battle.FAR:
            continue
        since = t - at  # (below 0 while a strike is on its way)
        if since > 2.5:
            continue
        on = _blow_on(bout, key, how)
        begun = _starts(blow)
        if how in ("hit", "miss", "help") and move and not any(begun < m <= t for m in moves):
            _move_fx(d, move, how, since, where[key], where[on], floor)  # (until the next move starts)
        x = where.get(on, xs[0])
        k = since / NUMBER_S
        if not 0 <= k <= 1:
            continue
        if how == "hit" and amount:
            text, colour = f"-{amount}", "#ff8a6b"
        elif how == "miss":
            text, colour = "Miss", "#d8e2dd"
        elif how == "help" and amount:
            text, colour = f"+{amount}", "#8ef0a0"
        elif how == "status":
            word = more[0] if more else move
            harm = bool(amount)
            text = f"-{amount}" if harm else str(word)
            colour = "#ffb04a" if harm else critter_types.COLORS.get(critter_move_fx.EFFECT_SHADES.get(move, ""), "#f2f7f3")
        else:
            continue
        img = _text(text, 26, colour, outline=True)
        d.save()
        d.opacity(min(1.0, 3 * (1 - k)))
        d.image(f"battle-num:{text}:{colour}", img, x - img.width() / 2, floor - SIDE * 1.15 - 34 * k - img.height() / 2,
                img.width(), img.height())
        d.restore()


def _move_fx(d, move: str, how: str, since: float, ux: float, fx: float, floor: float) -> None:
    if how == "help":
        start, dx = since + 0.1, 0.0
    else:
        start, dx = since + critter_move_fx.lands(move), fx - ux
    if not 0 <= start < critter_move_fx.length(move):
        return
    got = critter_move_fx.picture(move, int(start / critter_move_fx.STEP_S), SIDE * 0.8, dx, 0.0)
    if got is not None:
        key, picture, x, y = got
        d.image(key, picture, ux + x, floor - SIDE * 0.5 + y, picture.width(), picture.height())


def _plate_of(d, battle, viewer: str, t: float) -> None:
    side = _side_of(battle, viewer)
    _at, slot = _last_in(battle, viewer, t)
    team = battle.teams[viewer]
    f = team[slot]
    bout = battle.bout
    key = f"{viewer}#{slot}"
    if bout is not None and key in bout["fighters"]:
        hp, most = walker_battle.hp_at(bout, key, t)
        effect = walker_battle.effect_at(bout, key, t)
    else:
        hp, most, effect = f["hp"], f["most"], f.get("effect", "")
    dots = tuple("now" if i == slot and (hp > 0 or not battle.winner) else "out" if (i < slot or member["hp"] <= 0
                 and i != slot) else "up" for i, member in enumerate(team))
    pw, ph = PLATE
    x = 20 if side == 0 else W - 20 - pw
    plate = _plate(battle.names.get(viewer, "?"), _name(f), f["level"], f["types"], dots)
    d.image(f"battle-plate:{side}:{viewer}:{slot}:{dots}", plate, x, 16, pw, ph)
    share = max(0.0, min(1.0, hp / max(1, most)))
    colour = (125, 220, 138, 255) if share > 0.5 else (241, 201, 78, 255) if share > 0.2 else (239, 107, 91, 255)
    d.fill((44, 56, 53, 255), x + 14, 16 + 58, 232, 12)
    if share > 0:
        d.fill(colour, x + 14, 16 + 58, max(6.0, 232 * share), 12)
    words = _text(f"{round(hp)}/{most}", 13, "#e8f1ec", bold=False)
    d.image(f"battle-hp:{round(hp)}/{most}", words, x + pw - 14 - words.width(), 16 + 64 - words.height() / 2,
            words.width(), words.height())
    got = critter_move_fx.badge_picture(effect, 24) if effect else None
    if got is not None:
        bkey, badge = got
        kinds = len(critter_types.types_of(f["types"]))
        d.image(bkey, badge, x + pw - 14 - 26 * kinds - 4 - badge.width(), 16 + 37 - badge.height() / 2,
                badge.width(), badge.height())


# Chat -----------------------------------------------------------------------------------------------------------


class Reader:
    """Chat lines, once each. Commands count from when the leaf was made or last shown; names are taken from every
    line it hasn't read, so a viewer who chatted while it was hidden can still be challenged (Alder, 24/7 test)."""

    def __init__(self, now: float | None = None):
        self.version = -1
        self.seen_at = float("-inf")  # lines up to here are read
        self.act_after: float = time.monotonic() if now is None else now  # only lines after this start anything

    def wake(self, now: float | None = None) -> None:
        """Shown again: what chat said while hidden brings names, not battles; what it says from now on counts."""
        self.act_after = time.monotonic() if now is None else now
        self.seen_at = float("-inf")
        self.version = -1

    def read(self, battles: team_battle.Battles, settings: dict[str, Any], now: float, live: bool, say) -> None:
        if FEED.version == self.version:
            return
        self.version, lines = FEED.snapshot()
        newest = self.seen_at
        acts = max(self.act_after, self.seen_at)  # (a hidden add-on may set seen_at itself after a wake)
        for line in lines:
            if line.at <= self.seen_at:
                continue
            newest = max(newest, line.at)
            message = line.message
            if message.notice or not message.user or not settings.get(f"play_{message.platform}", True):
                continue  # (Quick Start's places: only those play)
            key = f"{message.platform}:{message.user_id or message.user.lower()}"
            if line.at <= acts or not live:
                battles.heard(key, message.user, _place(message))
                continue
            heard(battles, key, message.user, message.text, now, settings, say, _place(message))
        self.seen_at = newest


def _place(message) -> str:
    try:
        from sprigcast import chat_bot

        return chat_bot.reply_place(message)
    except Exception:  # noqa: BLE001 (no Chat Bot: its own platform)
        return str(getattr(message, "platform", "") or "")


def heard(battles: team_battle.Battles, key: str, name: str, text: str, now: float, settings: dict[str, Any],
          say, place: str = "") -> str:
    """One chat line. What it answered in chat ("" for nothing). say(line, viewers): the line, to those viewers'
    chats."""
    battles.heard(key, name, place)
    words = text.strip().split()
    if not words:
        return ""
    first = words[0].lower()
    answer = ""
    if first == "!battle":
        answer = battles.challenge(key, name, words[1] if len(words) > 1 else "", now,
                                   number(settings, "accept_s", team_battle.ACCEPT_S, 10, 120))
    elif first == "!accept":
        answer = battles.accept(key, now)
    elif first == "!team" and getattr(partners, "team_line", None) is not None:
        answer = partners.team_line(key, name, text)  # (Fennel's; "" when Chat Walkers just answered it)
    elif first.isdigit() and len(words) == 1:
        battles.pick(key, first, now)
    if answer:
        say(answer, battles.party(key))
    return answer


def places_of(battles: team_battle.Battles, viewers) -> tuple[str, ...]:
    """Where a line for these viewers goes: each one's own chat once (a YouTube viewer's on their stream's chat:
    YouTube's daily budget is shared, so nobody else's chat gets it). Twitch when none is known."""
    out = []
    for key in viewers:
        if str(key).startswith(walker_battle.AUTO):
            continue
        out.append(battles.places.get(key) or str(key).partition(":")[0] or "twitch")
    return tuple(dict.fromkeys(p for p in out if p))


def _say(settings: dict[str, Any], text: str, places: tuple[str, ...] = ("twitch",)) -> None:
    if not (settings.get("chat_replies", True) and live_for_viewers() is not None and places):
        return
    if places == ("twitch",):
        walker_chat.send(community.say, text)  # (Twitch alone: the bot or your own account; off the canvas's thread)
        return
    from sprigcast import chat_bot

    walker_chat.send(chat_bot.say, text, places)


def _test_battle(now: float) -> None:
    """A made-up battle (Apps battles.test, the Preview): house critters that keep no record and earn nothing."""
    rnd = random.Random()
    pool = list(range(1, 152))
    rnd.shuffle(pool)
    teams = {"test:a": [(n, False, rnd.randint(18, 26)) for n in pool[:3]],
             "test:b": [(n, False, rnd.randint(18, 26)) for n in pool[3:6]]}
    battle = team_battle.start("test:a", "test:b", {"test:a": "MossyMaple", "test:b": "NightOwlNia"}, now, teams)
    if battle is not None:
        team_battle.BATTLES.battle = battle


@register(KIND)
class CritterBattlesSource(Source):
    label = "Critter Battles"
    defaults = {"play_twitch": True, "play_youtube": True, "play_kick": True, "play_tiktok": True,
                "accept_s": team_battle.ACCEPT_S, "win_points": 50, "chat_replies": True}
    cards = (("Battles", ("play_twitch", "play_youtube", "play_kick", "play_tiktok", "accept_s", "win_points",
                          "chat_replies")),)
    ranges = {"accept_s": (10, 120, 5, "s"), "win_points": (0, 100000, 10, " points")}
    labels = {"accept_s": "Accept Time", "win_points": "Win Points", "chat_replies": "Chat Replies",
              "play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "play_tiktok": "TikTok"}
    # (user 2026-12-27, Petal's drawing for the shared plugin pop-up) Quick Start is where chat battles; the
    # battle's own rows next, Chat Replies with them (Petal 12-31: no step for a lone row). No Leaderboard:
    # it keeps no counts (wins count in Chat Walkers' board).
    steps = (("Quick Start", ("play_twitch", "play_youtube", "play_kick", "play_tiktok")),
             ("Battles", ("accept_s", "win_points", "chat_replies")))
    step_bars = {"play_twitch": "Chat Plays"}
    place_cards = ("play_twitch", "play_youtube", "play_kick", "play_tiktok")
    sleeps = True
    own_sprig = (W, H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        battle = team_battle.start("test:a", "test:b", {"test:a": "MossyMaple", "test:b": "NightOwlNia"}, 0.0,
                                   {"test:a": [(5, False, 24), (8, False, 24), (11, False, 22)],
                                    "test:b": [(47, False, 23), (77, False, 24), (89, False, 22)]})
        if battle is None:
            return None
        _SYNC.append(True)  # (drawn once: its critters can't arrive a moment later, so they're painted now)
        try:
            return draw(battle, 3.0).picture()
        finally:
            _SYNC.pop()

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [(f"{p}:battle", "A Critter Battle", p) for p in ("twitch", "youtube", "kick")]

    def simulate(self, simulation: str) -> bool:
        """A whole made-up battle on this leaf (as battles.test): house critters, nothing said in chat, no
        experience, points or critter health changed."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        _TEST.append(True)
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self.reader = Reader()
        walker_battle.warm_tables()  # the move tables, read on a worker before the first fight
        self._drew_at = 0.0
        self._empty_sent = False
        self.rnd = random.Random()
        self.status = "waiting for a !battle (while you're live)"
        _ON.add(self)  # until the engine puts it to sleep (not on air)

    @property
    def size(self) -> tuple[int, int]:
        return (W, H)

    def wake(self) -> None:
        _ON.add(self)
        self.reader.wake()
        self._empty_sent = False

    def sleep(self) -> None:
        _ON.discard(self)
        team_battle.BATTLES.clear()

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        battles = team_battle.BATTLES
        if battles.battle is None and now - self._drew_at < 0.25:
            return None  # (no battle: chat is read four times a second, nothing drawn)
        if now - self._drew_at < 1.0 / FPS - 0.002:
            return None
        self._drew_at = now
        settings = self.settings
        while _TEST:
            _TEST.pop()
            if battles.battle is None:
                _test_battle(now)
        live = live_for_viewers() is not None
        def say(line: str, viewers=()) -> None:
            _say(settings, line, places_of(battles, viewers))

        self.reader.read(battles, settings, now, live, say)
        for line, viewers in battles.tick(now, self.rnd, int(number(settings, "win_points", 50, 0, 100000))):
            say(line, viewers)
        battle = battles.battle
        if battle is None:
            self.status = "waiting for a !battle (while you're live)" if live else "off air: battles start while you're live"
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(W, H)
        self._empty_sent = False
        self.status = f"{battle.names.get(battle.a, '?')} vs {battle.names.get(battle.b, '?')}"
        d = draw(battle, now)
        return d if drawn.wanted() else d.picture()


NOWHERE = "No Critter Battles sprig is on air. Add one to a bloom (+ > Plugins), show that bloom, then try again."


def _test(api, data):
    """(Dew 12-29, build 11) only a Critter Battles leaf on air plays it: with none, say so instead of "started"."""
    if not _ON:
        log.info("critter battles: battles.test with no Critter Battles leaf on air")
        return {"started": False, "why": NOWHERE}
    if team_battle.BATTLES.battle is not None:
        return {"started": False, "why": "A Critter Battle is on now."}
    _TEST.append(True)
    return {"started": True}


def _get(api, data):
    battles = team_battle.BATTLES
    battle = battles.battle
    on = None
    if battle is not None:
        on = {"a": battle.names.get(battle.a, ""), "b": battle.names.get(battle.b, ""),
              "left": [battle.left(battle.a), battle.left(battle.b)], "winner": battle.names.get(battle.winner, "")}
    return {"battle": on, "waiting": len(battles.line), "asked": len(battles.asked)}


def _clear(api, data):
    battles = team_battle.BATTLES
    ended = battles.battle is not None
    waiting = len(battles.line) + len(battles.asked)
    battles.clear()
    log.info("critter battles: cleared by an app")
    return {"ended": ended, "dropped": waiting}


register_action("battles.test", "A made-up Critter Battle now (even off air), to see how it looks.", {}, _test)
register_action("battles.get", "The Critter Battle on now, and how many wait.", {}, _get)
register_action("battles.clear", "End the Critter Battle on now and drop the ones waiting and the open challenges "
                "(nobody wins; nothing is said in chat).", {}, _clear)
