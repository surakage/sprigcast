"""Critter Memes: viewers caption a Village Critter, one of your own pictures or a still of your webcam, in the
SprigCast Twitch extension or with !meme in chat, and once you say yes their meme pops up on stream for a few seconds
with their name.

Add Critter Memes (+ → Plugins → Critter Memes) to the blooms it should show on: it gets its own sprig filling the
canvas, on top, and stays see-through. Viewers open the extension on Twitch (the Memes tab), pick a picture and a
mood, write a top and a bottom line and send it for Chat Bot points (your "Leaves"). On YouTube and Kick (and Twitch
chat) they type !meme instead:

    !meme moplet shocked when the stream / starts on time

    Ask Me First       (on) each meme waits in Tools → Twitch Extension → Waiting for You, its picture shown, until
                       you say yes; no gives its points back
    Costs              points each meme costs (300)
    Each Viewer Waits  seconds between one viewer's memes (60)
    Your Pictures      a folder of your own pictures viewers can caption too (named after their files)
    Village Critters   all 151 critters, each in a pose and a funny face that fit the mood picked (user 2026-12-23
                       "random poses and funny expression so they can be meme worthy")
    Your Webcam        (off) viewers caption a still of your camera, taken as they send it, only while the camera is
                       showing on stream and not on a break; every webcam meme waits for your yes, and a no throws
                       the still away. It's never sent anywhere but your own stream.
    Look               Classic Meme, Speech Bubble, Polaroid, or a surprise each time
    Pop Sound          a pop as each meme shows, and its volume
    Meme Wall          (off) every meme shown saved as a picture in a folder, for highlights after the stream
    Shows For          how long each meme stays (8 s); memes take turns
    Where              the middle, or a corner
    Blocked Words      words a caption can't have (links never can); viewers on the Chat Bot's Ignore List can't send

Captions are checked twice: when sent, and again before they show. Nothing a viewer writes goes to the log. A meme is
made once off the render thread (its picture, its pose, its marks), so on stream it costs what a picture does.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import meme_moods, plugin_store
from sprigcast.chat.feed import FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_memes", "name": "Critter Memes", "version": 80, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "The SprigCast Twitch extension, and !meme in Twitch, YouTube and Kick chat",
          "needs": ("The SprigCast Twitch extension, for viewers to make memes with pictures (optional)",
                    "The Chat Bot with Points on, for !meme in chat (optional)",
                    "A camera on stream, for Snap the Streamer (optional)",),
          "about": "Viewers caption our critters, your own pictures or your webcam; you say yes, it pops up on stream.",
          "new": "Its settings fit the new plugin pop-up: Quick Start has Chat Can Send Memes and Ask Me First, then Sending, "
                 "Pictures and On Screen."}

KIND = "critter_memes"
W, H = 1920, 1080
CARD = 560  # the meme's picture, in canvas pixels
LINE_MOST = 60
PICTURE_TYPES = (".png", ".webp", ".jpg", ".jpeg", ".gif")
MOVING_TYPES = (".gif", ".webp")
# A moving meme (user 2026-12-23 "also gifs as well"): at most this many cards, made only for the meme that's showing
# and let go after it (about 33 MB for its few seconds), from at most this much of the GIF.
MOVES_MOST, MOVES_S, MOVING_BYTES, MOVING_PIXELS = 24, 4.0, 16 * 1024 * 1024, 4_000_000
CUSTOM_MOST = 24
QUEUE_MOST = 20  # memes in line to show at most: past it a new one is refused before its points are taken
WALL_MOST = 500  # pictures the Meme Wall keeps at most (the oldest go)
THUMB_PX = 96  # the extension's small pictures of yours (the helper's limit)
CAM = "cam"  # the picture id of your webcam
SNAPS_MOST = 12  # webcam stills kept waiting for a yes at most (each a small picture, in memory only)
POP_S = 0.35
WHERE = (("middle", "Middle"), ("top_left", "Top Left"), ("top_right", "Top Right"), ("bottom_left", "Bottom Left"),
         ("bottom_right", "Bottom Right"))
LOOKS = (("random", "Surprise Me"), ("classic", "Classic Meme"), ("bubble", "Speech Bubble"), ("polaroid", "Polaroid"))
LOOK_IDS = tuple(i for i, _n in LOOKS[1:])
# Snap the Streamer on Twitch (user 2026-12-23 "make taking a pic of the streamer use bits"): one of the snap-<n>
# Bits products in the extension's developer console, or Leaves. YouTube and Kick have no Bits: Leaves there.
SNAP_PRICES = (("0", "Leaves (like other memes)"), ("25", "25 Bits"), ("50", "50 Bits"), ("100", "100 Bits"),
               ("250", "250 Bits"), ("500", "500 Bits"))
SNAP_CREDIT = "snap_bits"  # Bits kept toward a snap, when they paid less than the Snap Price (it went up meanwhile)
SNAP = "snap"  # a saved snap, in the viewer's Pouch (Bits can't be given back, so a snap that isn't shown is kept)
LINK = re.compile(r"https?:|www\.|\.(com|net|org|tv|gg|ly|io)\b", re.IGNORECASE)
CHAT_PLACES = ("twitch", "youtube", "kick")

_LOCK = threading.Lock()
QUEUE: deque = deque()  # memes to show, in turn (QUEUE_MOST checked before points are taken)
_NOW: dict[str, Any] = {}  # the meme on screen: {"meme", "at"}
_SETTINGS: dict[str, Any] = {}
_ON: set[str] = set()  # the Critter Memes leaves loaded now (none: a yes gives the points back)
_LAST: dict[str, float] = {}  # viewer -> when their last meme was sent (Each Viewer Waits)
_SNAPS: dict[str, Any] = {}  # "cam<n>" -> its webcam still (QImage), until it shows or is said no to
_POPS: list[int] = [0]  # memes started since the mixer last looked (Pop Sound)


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def _all(settings: dict[str, Any]) -> dict[str, Any]:
    return {**CritterMemesSource.defaults, **settings}


def critters() -> list[tuple[str, str]]:
    """[(id, name)] of every Village Critter (their art ships with the extension too)."""
    from sprigcast import community

    return [(f"c:{art}", name) for _num, name, art in community.village()]


# From SprigCast, not from beside this file: adding a plugin copies only its .py, so its pictures were never found
TEMPLATES = plugin_store.STORE_DIR / "assets" / "critter_memes" / "templates"
_TEMPLATES: list = []


def templates() -> list[dict[str, str]]:
    """The free meme templates that ship with SprigCast (user 2026-12-23 "commercial free meme templates ... just the
    image"): our own critters acting out meme ideas first ("critter versions but they have to look proper"), then CC0
    or public domain pictures, each with its source (templates.json beside them, and Third-party notices)."""
    if not _TEMPLATES:
        try:
            rows = json.loads((TEMPLATES / "templates.json").read_text("utf-8")).get("templates") or []
        except (OSError, ValueError):
            rows = []
        _TEMPLATES.append([r for r in rows if isinstance(r, dict) and r.get("id")
                           and (TEMPLATES / str(r.get("file"))).is_file()])
    return _TEMPLATES[0]


def custom_pictures(settings: dict[str, Any]) -> list[Path]:
    folder = str(settings.get("folder") or "").strip().strip('"')
    if not folder:
        return []
    try:
        found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in PICTURE_TYPES and p.is_file())
    except OSError:
        return []
    return found[:CUSTOM_MOST]


def your_folder() -> Path:
    """Where Open makes a folder for your own pictures and GIFs, when none is picked yet."""
    return _pictures_dir() / "SprigCast Meme Pictures"


def _folder_words(values: dict[str, Any]) -> str:
    folder = str(values.get("folder") or "").strip().strip('"')
    if not folder:
        # (Petal 2026-12-27) no grey line: Open says it, and makes one in your Pictures folder. A no-break space,
        # because the pop-up shows a line's button only beside words, until its folder row has its own Open.
        return "\u00a0"
    if not Path(folder).is_dir():
        return "That Folder Isn't There Now"
    many = len(custom_pictures(values))
    return f"{many} Picture{'' if many == 1 else 's'} Ready" if many else "No Pictures Yet"


def _open_folder(dialog) -> None:
    """Open, beside Your Pictures: the folder in the computer's own file window (made and picked if there was none)."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    edit = dialog.fields["folder"]
    folder = Path(edit.text().strip().strip('"') or your_folder())
    try:
        if not edit.text().strip():
            folder.mkdir(parents=True, exist_ok=True)
            edit.setText(str(folder))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
    except OSError:
        log.info("critter memes: the pictures folder couldn't be made")
    dialog._show_rows()


def _custom_id(path: Path) -> str:
    return f"my:{path.stem[:30]}"


def _custom_name(path: Path) -> str:
    return path.stem.replace("_", " ").replace("-", " ").title()[:30]


def pictures(settings: dict[str, Any]) -> list[list]:
    """What viewers can caption: [id, name] (your webcam, when it's on, is "cam")."""
    s = _all(settings)
    out = [[CAM, "Your Webcam"]] if s.get("webcam") else []
    out += [[i, n] for i, n in critters()] if s.get("critters", True) else []
    out += [[f"t:{t['id']}", str(t.get("name") or t["id"])] for t in templates()] if s.get("templates", True) else []
    out += [[_custom_id(p), _custom_name(p)] for p in custom_pictures(s)]
    return out


def snap_bits(settings: dict[str, Any]) -> int:
    """What Snap the Streamer costs in Bits on Twitch (0: Leaves, like any meme)."""
    value = str(settings.get("snap_bits", "100"))
    return int(value) if value in {v for v, _n in SNAP_PRICES} else 100


def _keep_snap(key: str, name: str) -> None:
    from sprigcast import acorn_extras

    acorn_extras.pouch_add(key, SNAP, 1, name)


def _credit_snap(key: str, name: str, bits: int, price: int) -> str:
    """Bits below the Snap Price (it went up while they paid): kept as credit; enough credit becomes a saved snap."""
    from sprigcast import acorn_extras

    have = acorn_extras.pouch(key).get(SNAP_CREDIT, 0) + bits
    made = have // price
    left = have - made * price
    while acorn_extras.pouch(key).get(SNAP_CREDIT, 0) and acorn_extras.pouch_take(key, SNAP_CREDIT):
        pass
    if left:
        acorn_extras.pouch_add(key, SNAP_CREDIT, left, name)
    if made:
        acorn_extras.pouch_add(key, SNAP, made, name)
        return f"A snap is {price} Bits now. Your {bits} Bits made a saved snap: use it any time."
    return f"A snap is {price} Bits now. Your {bits} Bits are saved: {left} of {price} toward your next snap."


def menu(settings: dict[str, Any]) -> dict:
    """For the extension's Memes tab: {"cost", "ask", "wait", "critters": all the extension's own critters or none,
    "cam": your webcam can be snapped, "moods": [[id, name]], "pics": [[id, name]] of your own pictures}. The 151
    critters aren't listed (the extension has them): the lists stay small."""
    s = _all(settings)
    return {"cost": int(_n(s, "cost", 300, 0, 10_000_000)), "ask": bool(s.get("ask_first", True)),
            "wait": int(_n(s, "wait_s", 60, 0, 3600)), "critters": bool(s.get("critters", True)),
            "cam": bool(s.get("webcam")), "snap_bits": snap_bits(s) if s.get("webcam") else 0, "moods": [list(m) for m in meme_moods.MOODS] if s.get("poses", True) else [],
            "pics": [[_custom_id(p), _custom_name(p)] for p in custom_pictures(s)],
            "templates": [[f"t:{t['id']}", str(t.get("name") or t["id"]), *([1] if t.get("moves") else [])]  # 1 = moves
                          for t in templates()]
            if s.get("templates", True) else []}


_THUMBS: dict[tuple, str] = {}


def thumbnails(settings: dict[str, Any]) -> dict[str, str]:
    """{"my:<name>": "data:image/...;base64,..."} small pictures of your own (on the UI thread), so viewers see what
    they caption (user list item 4): sent with Acorn Toss's, inside the same limit."""
    out = {}
    for path in custom_pictures(_all(settings)):
        try:
            key = (str(path), path.stat().st_mtime_ns)
        except OSError:
            continue
        if key not in _THUMBS:
            _THUMBS[key] = _thumb(path)
            if len(_THUMBS) > 4 * CUSTOM_MOST:
                _THUMBS.pop(next(iter(_THUMBS)))
        if _THUMBS[key]:
            out[_custom_id(path)] = _THUMBS[key]
    return out


def _qimage(picture):
    """A Pillow picture as a QImage of its own."""
    from PySide6.QtGui import QImage

    rgba = picture.convert("RGBA")
    return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


def _read(path: Path):
    """A picture file as a QImage; a GIF's first frame (Pillow reads it: Qt's GIF reader isn't in every build)."""
    from PySide6.QtGui import QImage

    if path.suffix.lower() != ".gif":
        return QImage(str(path))
    try:
        from PIL import Image

        with Image.open(path) as opened:
            return _qimage(opened)
    except Exception:  # noqa: BLE001 (a broken file is no picture)
        return QImage()


def _file_of(picture: str, settings: dict[str, Any], moving: bool = False) -> Path | None:
    """The file behind one of your pictures or a free template (`moving`: a template's film clip, if it has one)."""
    if picture.startswith("my:"):
        return next((p for p in custom_pictures(settings) if p.stem[:30] == picture[3:]), None)
    if picture.startswith("t:"):
        row = next((t for t in templates() if t["id"] == picture[2:]), None)
        return TEMPLATES / str(moving and row.get("moves") or row["file"]) if row else None
    return None


def moves(path: Path) -> tuple[list, float]:
    """(a GIF's or moving WebP's frames as small QImages, how long each shows), evenly picked from its first MOVES_S
    seconds; ([], 0) for a still picture or one too big to play lightly. On the pictures lane, never the window's."""
    try:
        if path.suffix.lower() not in MOVING_TYPES or path.stat().st_size > MOVING_BYTES:
            return [], 0.0
        from PIL import Image

        with Image.open(path) as film:
            count = int(getattr(film, "n_frames", 1))
            if count < 2 or film.width * film.height > MOVING_PIXELS:
                return [], 0.0
            ends, length = [], 0.0
            for i in range(count):  # when each frame ends
                film.seek(i)
                if film.format == "WEBP":
                    film.load()  # (its duration is known only once it's read)
                held = float(film.info.get("duration") or 100) / 1000
                length += held if held >= 0.02 else 0.1  # as browsers play a GIF that says 0
                ends.append(length)
                if length >= MOVES_S:
                    break
            many = min(MOVES_MOST, len(ends))
            out, at = [], -1
            for k in range(many):
                want = next(i for i, end in enumerate(ends) if end > length * k / many or i == len(ends) - 1)
                if want != at or not out:
                    film.seek(want)
                    small = film.convert("RGBA")
                    small.thumbnail((CARD, CARD))
                    out.append(_qimage(small))
                    at = want
                else:
                    out.append(out[-1])
            return out, length / many
    except Exception:  # noqa: BLE001 (a broken GIF shows as a still)
        log.info("critter memes: a moving picture couldn't be read")
        return [], 0.0


def _make_moves(meme: dict, settings: dict[str, Any]) -> None:
    """The showing meme's cards, one for each frame of its GIF (on the pictures lane); then the Meme Wall's GIF."""
    path = _file_of(str(meme.get("id") or ""), settings, moving=True)
    arts, held = moves(path) if path is not None and settings.get("animate", True) else ([], 0.0)
    cards = []
    for art in arts:
        with _LOCK:
            if _NOW.get("meme") is not meme:
                return  # it left already
        cards.append(make(meme, settings, art))
    if cards:
        meme["held"] = held
        meme["cards"] = cards
    if settings.get("wall"):
        from sprigcast.core import workers

        workers.run(save_to_wall, meme["picture"], str(meme.get("name") or ""), settings, None, cards, held,
                    name="meme wall")  # (a GIF takes a moment to write: not on the pictures lane)


def _thumb(path: Path) -> str:
    import base64

    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage

    image = _read(path)
    if image.isNull():
        return ""
    image = image.scaled(THUMB_PX, THUMB_PX, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    for kind, quality in (("webp", 80), ("png", -1), ("webp", 50)):
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if image.save(buffer, kind.upper(), quality) and data.size():
            url = f"data:image/{kind};base64," + base64.b64encode(bytes(data)).decode("ascii")
            if len(url) <= 12 * 1024:
                return url
    return ""


def clean_line(text: str) -> str:
    return " ".join(str(text or "").split())[:LINE_MOST]


def blocked(text: str, settings: dict[str, Any]) -> bool:
    """A caption that can't show: a link, or one of Blocked Words (whole words, any case)."""
    if LINK.search(text):
        return True
    words = [w.strip().lower() for w in re.split(r"[,\n]", str(settings.get("blocked") or "")) if w.strip()]
    low = f" {re.sub(r'[^a-z0-9 ]+', ' ', text.lower())} "
    return any(f" {re.sub(r'[^a-z0-9 ]+', ' ', w).strip()} " in low for w in words if w)


def _ignored(place: str, name: str) -> bool:
    try:
        from sprigcast import ignored

        return ignored.is_ignored(place, name)
    except Exception:  # noqa: BLE001 (tests without the app's files)
        return False


# Your webcam (user 2026-12-23 "allow users to take a picture of my webcam and create memes with them") ----------


def _webcam(api) -> str:
    """The camera on stream now (never a capture card): its source id, or "" when none is showing or it's a break."""
    if api is None:
        return ""
    try:
        from sprigcast import chat_extras, plugin_hooks
        from sprigcast.sources.camera import is_capture_card

        if chat_extras.on_break():
            return ""
        showing = plugin_hooks.on_air_sources(api.col)
    except Exception:  # noqa: BLE001 (no window yet)
        return ""
    for config in api.col.sources:
        if config.kind == "camera" and config.id in showing and \
                not is_capture_card(str((config.settings or {}).get("name") or config.name)):
            return config.id
    return ""


def _snap(api, source_id: str, snap: str) -> None:
    """The camera's next picture becomes the still `snap` (handed over on the render thread: only copied there)."""
    def got(picture) -> None:
        if picture is None or getattr(picture, "ndim", 0) != 3 or not picture.shape[0]:
            return
        from PySide6.QtGui import QImage

        h, w = picture.shape[:2]
        image = QImage(np.ascontiguousarray(picture).data, w, h, w * 4,
                       QImage.Format.Format_RGBA8888_Premultiplied).copy()
        with _LOCK:
            _SNAPS[snap] = image
            while len(_SNAPS) > SNAPS_MOST:
                _SNAPS.pop(next(iter(_SNAPS)))
        try:
            from sprigcast import viewer_requests

            viewer_requests.poke()  # Waiting for You shows the still
        except Exception:  # noqa: BLE001
            pass

    api.grab_picture(source_id, got)


# Viewers' memes -----------------------------------------------------------------------------------------------------


def from_viewer(key: str, name: str, picture: str, top: str, bottom: str, mood: str = "random",
                place: str = "twitch", now: float | None = None, api=None, credit: bool = True, bits: int = 0,
                saved: bool = False) -> str:
    """A meme from the Twitch extension or !meme (the UI thread): what to tell the viewer. credit False: the viewer
    chose to leave their name off (not under the meme, not said in chat, not on the Meme Wall; only you see it, on
    the Yes card). bits: Twitch Bits paid for Snap the Streamer (the helper checked the receipt); saved: a snap kept
    in the viewer's Pouch is used. Bits can't be given back, so a paid snap that can't go on is kept for next time."""
    from sprigcast import acorn_extras, viewer_requests

    def refuse(why: str) -> str:
        if bits > 0:
            _keep_snap(key, name)
            return f"Thanks for the {bits} Bits! {why} Your snap is saved for next time."
        return f"{why} Your saved snap is still yours." if saved else why

    if saved and (picture != CAM or not acorn_extras.pouch(key).get(SNAP)):
        return "You don't have a saved snap." if picture == CAM else "A saved snap is for Snap the Streamer."
    settings = dict(_SETTINGS)
    if not settings or not _ON:
        return refuse("Critter Memes isn't on screen right now.")
    if bits > 0 and picture != CAM:
        return refuse("Bits only pay for Snap the Streamer.")
    if 0 < bits < snap_bits(settings):  # an older, cheaper product (the price went up): never lost, saved toward one
        return _credit_snap(key, name, bits, snap_bits(settings))
    paid = bits > 0 or saved
    if picture == CAM and place == "twitch" and snap_bits(settings) and not paid:
        return "Snap the Streamer takes Bits: send it from the Twitch extension under the stream."
    if _ignored(place, name):
        return refuse("Memes can't be sent from this account.")
    now = time.monotonic() if now is None else now
    wait = _n(settings, "wait_s", 60, 0, 3600)
    left = wait - (now - _LAST.get(key, -1e9))
    if left > 0 and bits <= 0:  # (a purchase goes through: Twitch's box was the wait)
        return refuse(f"You can send another meme in {int(left) + 1} s.")
    top, bottom = clean_line(top), clean_line(bottom)
    if not (top or bottom):
        return refuse("Write a caption first.")
    if blocked(f"{top} {bottom}", settings):
        return refuse("That caption can't be shown. Try other words (and no links).")
    choice = next((row for row in pictures(settings) if row[0] == picture), None)
    if choice is None:
        return refuse("That picture isn't one you can caption right now.")
    webcam = ""
    if picture == CAM:
        if api is None:
            from sprigcast import community

            api = community.window_api()
        webcam = _webcam(api)
        if not webcam:
            return refuse("The streamer's webcam isn't on stream right now.")
    with _LOCK:
        full = len(QUEUE) >= QUEUE_MOST
    ask = bool(settings.get("ask_first", True)) or picture == CAM  # a webcam meme always waits for a yes
    if full and not ask:
        return refuse("Lots of memes are in line already. Try again in a minute.")
    cost = 0 if paid else int(_n(settings, "cost", 300, 0, 10_000_000))
    seed = random.randrange(1 << 30)
    look = str(settings.get("look") or "classic")
    look = random.Random(seed).choice(LOOK_IDS) if look not in LOOK_IDS else look
    mood = mood if mood in meme_moods.MOOD_IDS else "random"
    meme = {"id": picture, "top": top, "bottom": bottom, "name": str(name)[:40] if credit else "", "mood": mood,
            "seed": seed, "look": look}
    if not credit:
        meme["anon"] = True
    if webcam:
        meme["snap"] = f"cam{seed}"
    if paid:
        meme["paid"] = True  # a no, or one that can't show, saves the snap again
    if ask:
        if saved and not acorn_extras.pouch_take(key, SNAP):
            return "You don't have a saved snap."
        what = f"Meme: {choice[1]}" + (f" ({bits} Bits)" if bits > 0 else " (saved snap)" if saved else "")
        asked, told = viewer_requests.ask("meme", key, name, what, cost, place,
                                          **{k: v for k, v in meme.items() if k != "name"})
        if not asked:
            if saved:
                _keep_snap(key, name)
            return refuse(told) if bits > 0 else told
        _LAST[key] = now
        if webcam:
            _snap(api, webcam, meme["snap"])
        return told
    why = viewer_requests.charge(key, cost, place)
    if why:
        return why
    _LAST[key] = now
    show(meme)
    return "Your meme is in line to show!"


def show(meme: dict) -> bool:
    """A meme takes its turn on stream (said yes to, or from Ask Me First being off). False: it can't (Critter Memes
    isn't on, its caption is blocked now, or its webcam still is gone), so its points go back."""
    settings = dict(_SETTINGS)
    if not _ON or not settings:
        return False
    if blocked(f"{meme.get('top', '')} {meme.get('bottom', '')}", settings):
        return False  # Blocked Words changed since it was sent
    row = {k: str(meme.get(k) or "") for k in ("id", "top", "bottom", "name", "mood", "look", "snap")}
    row["seed"] = int(meme.get("seed") or 0)
    if meme.get("anon"):
        row["name"] = ""  # (the Yes card's row still names the viewer for you; the meme doesn't)
    if row["snap"]:
        with _LOCK:
            still = _SNAPS.pop(row["snap"], None)
        if still is None:
            return False
        row["still"] = still
    with _LOCK:
        QUEUE.append(row)
    from sprigcast.core import workers

    workers.picture(_make_for, row, settings, name="critter memes")  # ready before its turn, never on the render thread
    log.info("critter memes: a meme is in line to show")
    return True


def _make_for(row: dict, settings: dict[str, Any]) -> None:
    try:
        picture = make(row, settings)
    except Exception:  # noqa: BLE001 (it's dropped, not the stream)
        log.warning("critter memes: a meme couldn't be made", exc_info=True)
        picture = None
    row["picture"] = picture if picture is not None else False


def _approved(row: dict) -> bool:
    try:
        shown = show(row)
    except Exception:  # noqa: BLE001 (viewer_requests logs it; the snap still has to be kept)
        shown = False
    if not shown and row.get("paid"):
        _keep_snap(str(row.get("key") or ""), str(row.get("name") or ""))  # (Bits can't go back: the snap can)
    return shown


def _declined(row: dict) -> None:
    if row.get("snap"):
        with _LOCK:
            _SNAPS.pop(str(row["snap"]), None)  # a no throws the still away
    if row.get("paid"):
        _keep_snap(str(row.get("key") or ""), str(row.get("name") or ""))  # and the viewer keeps their snap


try:
    from sprigcast import viewer_requests as _requests

    _requests.on_approved("meme", _approved)
    _requests.on_declined("meme", _declined)
except Exception:  # noqa: BLE001 (tests without the app)
    pass


# The meme's picture: the critter in its pose (or yours, or your webcam), the two lines, and who made it ------------


def _picture_of(meme: dict, settings: dict[str, Any]):
    """(the picture, its marks' head point or None): a critter posed for its mood, your picture, or the webcam still."""
    from PySide6.QtGui import QImage

    from sprigcast import community

    picture = str(meme.get("id") or "")
    if picture == CAM:
        still = meme.get("still")
        if still is None:
            with _LOCK:
                still = _SNAPS.get(str(meme.get("snap") or ""))
        return still
    if picture.startswith("c:"):
        if settings.get("poses", True):
            posed = meme_moods.pose(picture[2:], str(meme.get("mood") or "random"), int(meme.get("seed") or 0))
            if posed is not None:
                return posed[0]
        path = community.sample_art(picture[2:])
        return QImage(path) if path else None
    path = _file_of(picture, settings)
    return _read(path) if path is not None else None


def _font(size: float, weight=None):
    from PySide6.QtGui import QFont

    font = QFont("Nunito")
    font.setWeight(weight if weight is not None else QFont.Weight.Black)
    font.setPixelSize(int(size))
    return font


def _fit_rows(text: str, most_w: float, size: float, least: float = 24):
    """(font, rows) for `text` in rows at most most_w wide: one row when it fits, else two."""
    from PySide6.QtGui import QFontMetricsF

    while size > least:
        if QFontMetricsF(_font(size)).horizontalAdvance(text) <= most_w:
            break
        size -= 2
    font = _font(size)
    metrics = QFontMetricsF(font)
    if metrics.horizontalAdvance(text) > most_w:
        half = text.rfind(" ", 0, len(text) // 2 + 6)
        return font, ([text[:half], text[half + 1:]] if half > 0 else [text])
    return font, [text]


def _outlined_text(p, font, rows: list[str], centre_x: float, first_baseline: float, fill: str, ink: float) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPainterPath, QPen

    metrics = QFontMetricsF(font)
    for i, row in enumerate(rows):
        path = QPainterPath()
        path.addText(centre_x - metrics.horizontalAdvance(row) / 2, first_baseline + i * metrics.height(), font, row)
        if ink:
            p.setPen(QPen(QColor("#0b100d"), ink, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fill))
        p.drawPath(path)


def _fit_art(art, w: float, h: float, fill: bool = False):
    from PySide6.QtCore import Qt

    keep = Qt.AspectRatioMode.KeepAspectRatioByExpanding if fill else Qt.AspectRatioMode.KeepAspectRatio
    return art.scaled(int(w), int(h), keep, Qt.TransformationMode.SmoothTransformation)


def _name_tag(p, name: str, w: float, y: float) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF

    if not name:
        return
    font = _font(26, QFont.Weight.Bold)
    p.setFont(font)
    label = f"by {name}"
    pw = QFontMetricsF(font).horizontalAdvance(label) + 40
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(21, 28, 25, 230))
    p.drawRoundedRect(QRectF((w - pw) / 2, y, pw, 44), 22, 22)
    p.setPen(QColor("#8fd46b"))
    p.drawText(QRectF(0, y, w, 44), Qt.AlignmentFlag.AlignCenter, label)


def _is_photo(meme: dict) -> bool:
    """A webcam still or a free template: a whole picture that fills its frame (a critter stands in it)."""
    return meme.get("id") == CAM or str(meme.get("id") or "").startswith("t:")


def _classic(p, meme: dict, art, w: int) -> None:
    """The classic: a dark card, the picture, big outlined white lines at the top and the bottom."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QFontMetricsF, QPen

    p.setPen(QPen(QColor("#0b100d"), 4))
    p.setBrush(QColor("#151c19"))
    p.drawRoundedRect(QRectF(2, 2, w - 4, CARD - 4), 28, 28)
    if art is not None and not art.isNull():
        photo_like = _is_photo(meme)
        fit = _fit_art(art, w - 8 if photo_like else CARD * 0.9, CARD - 8 if photo_like else CARD * 0.78)
        p.save()
        if photo_like:  # a photo fills the card
            from PySide6.QtGui import QPainterPath

            clip = QPainterPath()
            clip.addRoundedRect(QRectF(4, 4, w - 8, CARD - 8), 26, 26)
            p.setClipPath(clip)
        p.drawImage(int((w - fit.width()) / 2), int((CARD - fit.height()) / 2), fit)
        p.restore()
    for text, top in ((meme.get("top", ""), True), (meme.get("bottom", ""), False)):
        if not text:
            continue
        font, rows = _fit_rows(text.upper(), w - 40, 58)
        metrics = QFontMetricsF(font)
        y0 = 22 + metrics.ascent() if top else CARD - 22 - metrics.descent() - metrics.height() * (len(rows) - 1)
        _outlined_text(p, font, rows, w / 2, y0, "#ffffff", 9)


def _bubble(p, meme: dict, art, w: int) -> None:
    """A speech bubble: the top line said by the critter in a comic bubble, the bottom line a caption under it."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QFontMetricsF, QPainterPath, QPen, QPolygonF

    p.setPen(QPen(QColor("#0b100d"), 4))
    p.setBrush(QColor("#1d2a24"))
    p.drawRoundedRect(QRectF(2, 2, w - 4, CARD - 4), 28, 28)
    said = meme.get("top", "") or meme.get("bottom", "")
    under = meme.get("bottom", "") if meme.get("top", "") else ""
    font, rows = _fit_rows(said, w - 110, 44, 22)
    metrics = QFontMetricsF(font)
    bubble_h = metrics.height() * len(rows) + 36
    art_top = 30 + bubble_h + 24
    art_h = CARD - art_top - (70 if under else 22)
    if art is not None and not art.isNull():
        fit = _fit_art(art, w * 0.86, max(80, art_h))
        p.drawImage(int((w - fit.width()) / 2), int(art_top + (art_h - fit.height()) / 2), fit)
    bubble = QPainterPath()
    bubble.addRoundedRect(QRectF(30, 26, w - 60, bubble_h), 34, 34)
    tail = QPainterPath()
    tail.addPolygon(QPolygonF([QPointF(w * 0.46, 22 + bubble_h), QPointF(w * 0.6, 22 + bubble_h),
                               QPointF(w * 0.5, art_top + 18)]))
    bubble = bubble.united(tail)
    p.setPen(QPen(QColor("#0b100d"), 6))
    p.setBrush(QColor("#ffffff"))
    p.drawPath(bubble)
    _outlined_text(p, font, rows, w / 2, 26 + 18 + metrics.ascent(), "#0b100d", 0)
    if under:
        font, rows = _fit_rows(under.upper(), w - 40, 40, 20)
        rows = rows[:1]
        _outlined_text(p, font, rows, w / 2, CARD - 24 - QFontMetricsF(font).descent(), "#ffd23f", 8)


def _polaroid(p, meme: dict, art, w: int) -> None:
    """A polaroid: a white photo frame, a little tilted, the lines written on its wide bottom edge."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QFontMetricsF, QPen

    p.save()
    p.translate(w / 2, CARD / 2)
    p.rotate(random.Random(int(meme.get("seed") or 0)).uniform(-4, 4))
    p.translate(-w / 2, -CARD / 2)
    p.setPen(Qt_no_pen())
    p.setBrush(QColor(0, 0, 0, 90))
    p.drawRoundedRect(QRectF(22, 18, w - 36, CARD - 22), 10, 10)  # its shadow
    p.setPen(QPen(QColor("#d9d4c7"), 2))
    p.setBrush(QColor("#fbf8f0"))
    p.drawRoundedRect(QRectF(14, 8, w - 36, CARD - 22), 8, 8)
    photo = QRectF(40, 34, w - 88, CARD - 190)
    p.setPen(Qt_no_pen())
    p.setBrush(QColor("#2b3a33"))
    p.drawRect(photo)
    if art is not None and not art.isNull():
        photo_like = _is_photo(meme)
        fit = _fit_art(art, photo.width() if photo_like else photo.width() * 0.95,
                       photo.height() if photo_like else photo.height() * 0.98, fill=photo_like)
        p.save()
        p.setClipRect(photo)
        p.drawImage(int(photo.center().x() - fit.width() / 2), int(photo.center().y() - fit.height() / 2), fit)
        p.restore()
    lines = [t for t in (meme.get("top", ""), meme.get("bottom", "")) if t]
    y = photo.bottom() + 16
    for text in lines:
        font, rows = _fit_rows(text, w - 100, 40, 20)
        rows = rows[:1]
        metrics = QFontMetricsF(font)
        _outlined_text(p, font, rows, w / 2 - 4, y + metrics.ascent(), "#2a2f2c", 0)
        y += metrics.height() + 4
    p.restore()


def Qt_no_pen():  # noqa: N802 (a small helper the looks share)
    from PySide6.QtCore import Qt

    return Qt.PenStyle.NoPen


_LOOK_PAINT = {"classic": _classic, "bubble": _bubble, "polaroid": _polaroid}


def make(meme: dict, settings: dict[str, Any], art=None):
    """The meme as one picture (CARD wide, a little taller for the name under it). Off the render thread."""
    from PySide6.QtGui import QImage, QPainter

    w, h = CARD, CARD + 56
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    art = art if art is not None else _picture_of(meme, settings)
    p = QPainter(image)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        _LOOK_PAINT.get(str(meme.get("look") or "classic"), _classic)(p, meme, art, w)
        _name_tag(p, str(meme.get("name") or ""), w, CARD + 6)
    finally:
        p.end()
    return image


paint_meme = make  # (its old name)

_PREVIEWS: dict[int, tuple] = {}  # a waiting row's n -> (what it was made from, its small picture or None while made)


def preview(row: dict, px: int = 120):
    """A waiting meme as it will show, small, for its Yes and No (asked on the UI thread). None while it's made (on
    the pictures lane, never the window's: a critter's film is read for it); Waiting for You is told when it's in."""
    with _LOCK:
        if row.get("id") == CAM and str(row.get("snap") or "") not in _SNAPS:
            return None  # its webcam still isn't in yet
    made_from = (row.get("id"), row.get("top"), row.get("bottom"), row.get("mood"), row.get("seed"), row.get("look"))
    n = int(row.get("n") or 0)
    got = _PREVIEWS.get(n)
    if got is not None and got[0] == made_from:
        return got[1]
    _PREVIEWS[n] = (made_from, None)
    while len(_PREVIEWS) > 40:
        _PREVIEWS.pop(next(iter(_PREVIEWS)))
    from sprigcast.core import workers

    workers.picture(_make_preview, n, dict(row), made_from, dict(_SETTINGS) or _all({}), px, name="critter memes")
    return None


def _make_preview(n: int, row: dict, made_from: tuple, settings: dict[str, Any], px: int) -> None:
    from PySide6.QtCore import Qt

    small = make(row, settings).scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
    if _PREVIEWS.get(n, (None,))[0] == made_from:
        _PREVIEWS[n] = (made_from, small)
        from sprigcast import viewer_requests

        viewer_requests.poke()


SAMPLE = {"id": "c:moplet", "top": "When the stream", "bottom": "starts on time", "name": "Fern", "mood": "shocked",
          "seed": 3, "look": "classic"}


def _spot(settings: dict[str, Any], w: float, h: float) -> tuple[float, float]:
    where = str(settings.get("where") or "middle")
    margin = 40
    x = {"top_left": margin, "bottom_left": margin, "top_right": W - w - margin, "bottom_right": W - w - margin}.get(
        where, (W - w) / 2)
    y = {"top_left": margin, "top_right": margin, "bottom_left": H - h - margin, "bottom_right": H - h - margin}.get(
        where, (H - h) / 2)
    return x, y


# The Meme Wall (user list item 9): every meme shown, kept as a picture -----------------------------------------------


def _pictures_dir() -> Path:
    from PySide6.QtCore import QStandardPaths

    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation) or Path.home())


def wall_folder(settings: dict[str, Any]) -> Path:
    folder = str(settings.get("wall_folder") or "").strip().strip('"')
    return Path(folder) if folder else _pictures_dir() / "SprigCast Memes"


def _save_gif(path: Path, cards: list, held: float) -> bool:
    """A moving meme's cards as a GIF, to share."""
    from PIL import Image
    from PySide6.QtGui import QImage

    frames = []
    for card in cards:
        rgb = card.convertToFormat(QImage.Format.Format_RGBA8888)
        frame = Image.frombuffer("RGBA", (rgb.width(), rgb.height()), bytes(rgb.constBits()), "raw", "RGBA",
                                 rgb.bytesPerLine(), 1)
        flat = Image.new("RGB", frame.size, (21, 28, 25))  # (a GIF has no soft edges)
        flat.paste(frame, mask=frame.getchannel("A"))
        frames.append(flat.quantize(128, Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE))
    part = path.with_suffix(".part")  # whole or not there: a folder being watched never sees half a GIF
    frames[0].save(part, "GIF", save_all=True, append_images=frames[1:], duration=max(20, int(held * 1000)), loop=0)
    part.replace(path)
    return True


def save_to_wall(picture, name: str, settings: dict[str, Any], when: datetime | None = None, cards: list | None = None,
                 held: float = 0.1) -> Path | None:
    """The meme as a PNG (a moving one as a GIF) in the Meme Wall's folder (on a worker), the oldest let go past WALL_MOST."""
    folder = wall_folder(settings)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        who = re.sub(r"[^A-Za-z0-9 _-]+", "", name)[:30].strip() or "viewer"
        path = folder / f"{(when or datetime.now()).strftime('%Y-%m-%d %H-%M-%S')} by {who}.{'gif' if cards else 'png'}"
        if not (_save_gif(path, cards, held) if cards else picture.save(str(path), "PNG")):
            return None
        kept = sorted(p for p in folder.glob("* by *.*") if p.suffix in (".png", ".gif"))
        for old in kept[:-WALL_MOST]:
            old.unlink(missing_ok=True)
        return path
    except OSError:
        log.info("critter memes: the Meme Wall folder couldn't be written")
        return None


# The pop (user list item 8): made once, the first time a meme shows ----------------------------------------------

_SFX: list = []


def pop_sound() -> np.ndarray:
    if not _SFX:
        from sprigcast.acorn_specials import loud
        from sprigcast.sources.audio import SAMPLE_RATE

        t = np.arange(int(SAMPLE_RATE * 0.32), dtype=np.float32) / SAMPLE_RATE
        pop = np.sin(2 * np.pi * (420 + 1400 * np.exp(-t * 28)) * t) * np.exp(-t * 14)  # a bright rising pop
        boing = np.sin(2 * np.pi * (260 + 60 * np.sin(t * 60)) * t) * np.exp(-t * 9) * 0.5 * (t > 0.05)
        mono = loud((pop + boing).astype(np.float32), 0.9)
        _SFX.append(np.stack([mono, mono], axis=1))
    return _SFX[0]


@register(KIND)
class CritterMemesSource(Source):
    label = "Critter Memes"
    defaults = {"ask_first": True, "cost": 300, "critters": True, "folder": "", "show_s": 8, "where": "middle",
                "size": 100, "blocked": "", "say_chat": True, "wait_s": 60, "poses": True, "webcam": False,
                "look": "classic", "sound": True, "sound_level": 100, "wall": False, "wall_folder": "",
                "chat": True, "snap_bits": "100", "templates": True, "animate": True}
    ranges = {"cost": (0, 10_000_000, 50, " leaves"), "show_s": (3, 60, 1, "s"), "size": (40, 200, 5, "%"),
              "wait_s": (0, 3600, 5, "s"), "sound_level": (0, 200, 5, "%")}
    choices = {"where": WHERE, "look": LOOKS, "snap_bits": SNAP_PRICES}
    labels = {"ask_first": "Ask Me First", "cost": "Each Meme Costs", "critters": "Village Critters",
              "folder": "Your Own Pictures and GIFs", "show_s": "Each Shows For", "where": "Where", "size": "Size",
              "blocked": "Blocked Words", "say_chat": "Say Each Meme In Chat",
              "wait_s": "Each Viewer Waits", "poses": "Funny Poses And Faces", "webcam": "Viewers Can Snap My Webcam",
              "snap_bits": "Snap Price On Twitch",
              "templates": "Free Meme Templates", "animate": "GIFs Play",
              "look": "Look", "sound": "Pop Sound", "sound_level": "Pop Volume", "wall": "Meme Wall",
              "wall_folder": "Meme Wall Folder", "chat": "Chat Can Send Memes"}
    cards = (("Memes", ("ask_first", "cost", "wait_s", "chat", "say_chat")),
             ("Pictures", ("critters", "poses", "templates", "folder", "animate", "webcam", "snap_bits")),
             ("On Screen", ("look", "show_s", "where", "size", "sound", "sound_level")),
             ("Meme Wall", ("wall", "wall_folder")), ("Safety", ("blocked",)))
    # (user 2026-12-27, Petal's rule for every plugin's pop-up) step 1 is Quick Start: only what gets memes going, the
    # chat command and whether you see each one first. Then a step for each thing a streamer changes.
    steps = (("Quick Start", ("chat", "ask_first")),
             ("Sending", ("cost", "wait_s", "say_chat", "blocked")),
             ("Pictures", ("critters", "poses", "templates", "folder", "animate", "webcam", "snap_bits")),
             ("On Screen", ("look", "show_s", "where", "size", "sound", "sound_level", "wall", "wall_folder")))
    step_tabs = {"Quick Start": "Start", "Sending": "Sending", "Pictures": "Pictures", "On Screen": "Screen"}
    step_bars = {"critters": "What Viewers Caption", "webcam": "Snap the Streamer",  # a long step's tinted panels
                 "look": "Each Meme", "wall": "Meme Wall"}
    long_text = ("blocked",)  # (Petal) a full-width box, like Critter Bingo's
    shows_when = {"sound_level": ("sound", (True,)), "wall_folder": ("wall", (True,)), "snap_bits": ("webcam", (True,))}
    notes = {"folder": (("folder",), _folder_words)}
    note_buttons = {"folder": ("Open", "Open the folder to add your own memes and GIFs", _open_folder,
                               lambda values: not values.get("folder") or Path(str(values["folder"]).strip().strip('"')).is_dir())}
    sleeps = True
    own_sprig = (W, H)
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        from PySide6.QtCore import QRectF

        s = {**cls.defaults, **settings}
        image, p = painted.canvas(W, H, detail)
        look = s.get("look") if s.get("look") in LOOK_IDS else "classic"
        meme = make({**SAMPLE, "look": look}, s)
        scale = _n(s, "size", 100, 40, 200) / 100
        w, h = meme.width() * scale, meme.height() * scale
        x, y = _spot(s, w, h)
        p.drawImage(QRectF(x, y, w, h), meme)
        p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:meme", "A Viewer's Meme", "twitch")]

    def simulate(self, simulation: str) -> bool:
        if simulation != "twitch:meme":
            return False
        look = self.settings.get("look") if self.settings.get("look") in LOOK_IDS else "classic"
        return show({**SAMPLE, "look": look, "seed": random.randrange(1 << 30), "mood": "random"})

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._made: tuple = ()  # (meme, its picture)
        self._empty_sent = False
        self._last_key = None
        self._playing: list[list] = []
        self._quiet = None
        self.status = "waiting for a meme"
        _ON.add(source_id)
        self._remember()

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def _remember(self) -> None:
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **self.settings})

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._remember()
        self._made = ()

    def wake(self) -> None:
        self._remember()

    def stop(self) -> None:
        _ON.discard(self.id)
        if not _ON:
            with _LOCK:
                QUEUE.clear()
                _NOW.clear()
                _SNAPS.clear()

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        stay = _n(self.settings, "show_s", 8, 3, 60)
        with _LOCK:
            if _NOW and now - _NOW["at"] >= stay + POP_S:
                _NOW.clear()
            while not _NOW and QUEUE and QUEUE[0].get("picture") is not None:  # the next one, once it's made
                meme = QUEUE.popleft()
                if meme["picture"] is False:
                    continue  # it couldn't be made
                _NOW.update(meme=meme, at=now)
                _POPS[0] += 1
                self._started(meme)
            showing = dict(_NOW)
        if not showing:
            self.status = "waiting for a meme"
            if self._empty_sent:
                return None
            self._empty_sent = True
            self._last_key = None
            return painted.clear_frame(W, H)
        meme, age = showing["meme"], now - showing["at"]
        cards = meme.get("cards")  # a GIF's, once they're made
        picture = cards[int(age / meme["held"]) % len(cards)] if cards else meme["picture"]
        # pops in, holds, shrinks away
        grow = min(1.0, age / POP_S)
        leave = max(0.0, min(1.0, (age - stay) / POP_S))
        pop = (0.6 + 0.4 * grow + 0.06 * (1 - abs(1 - 2 * grow))) * (1 - 0.4 * leave)
        opacity = min(1.0, grow * 2) * (1 - leave)
        key = (id(meme), id(picture), round(pop, 3), round(opacity, 3))
        if key == self._last_key:
            return None
        self._last_key, self._empty_sent = key, False
        self.status = "showing a meme"
        scale = _n(self.settings, "size", 100, 40, 200) / 100
        w, h = picture.width() * scale, picture.height() * scale
        x, y = _spot(self.settings, w, h)
        d = drawn.Drawn(W, H)
        d.save()
        d.translate(x + w / 2, y + h / 2)
        d.opacity(opacity)
        d.image(f"meme:{id(meme)}", picture, -w * pop / 2, -h * pop / 2, w * pop, h * pop)
        d.restore()
        return d if drawn.wanted() else d.picture()

    def _started(self, meme: dict) -> None:
        """A meme's first moment on screen: said in chat, kept on the Meme Wall (both off this thread)."""
        settings = dict(self.settings)
        if settings.get("say_chat", True):
            from sprigcast import community

            community.say(f"A meme from {meme['name']} is on screen!" if meme.get("name") else "A new meme is on screen!")
        if str(meme.get("id") or "").startswith(("my:", "t:")) and settings.get("animate", True):  # it may move: its cards, then the wall
            from sprigcast.core import workers

            workers.picture(_make_moves, meme, _all(settings), name="moving meme")
        elif settings.get("wall"):
            from sprigcast.core import workers

            workers.run(save_to_wall, meme["picture"], str(meme.get("name") or ""), _all(settings), name="meme wall")

    # Sound (mixer thread): a pop as each meme shows ----------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        if _POPS[0]:
            _POPS[0] = 0
            if self.settings.get("sound", True):
                self._playing.append([pop_sound(), 0])
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-4:]
        level = _n(self.settings, "sound_level", 100, 0, 200) / 100
        return np.clip(block * level, -1.0, 1.0).astype(np.float32)


# !meme in chat (user list item 10): YouTube and Kick viewers, and Twitch chat too, with Chat Bot points -------------

_CHAT: dict[str, Any] = {"version": -1, "seen": None}
HOW = ("Make a meme: !meme <critter> <mood> top line / bottom line (try !meme moplet shocked me / when the stream "
       "ends). Start with !meme anon to leave your name off.")
NO_NAME = ("anon", "noname", "nameless")


def split_credit(text: str) -> tuple[str, bool]:
    """!meme anon ... -> ("!meme ...", False): the viewer leaves their name off the meme."""
    words = str(text or "").split()
    if len(words) > 1 and words[1].lower() in NO_NAME:
        return " ".join(words[:1] + words[2:]), False
    return str(text or ""), True


def parse_command(text: str, settings: dict[str, Any]) -> tuple[str, str, str, str] | None:
    """!meme [critter|cam|random] [mood] top / bottom -> (picture, mood, top, bottom); None: not enough to make one."""
    words = str(text or "").split()[1:]
    if not words:
        return None
    names = {n.lower(): i for i, n in critters()} if settings.get("critters", True) else {}
    picture = ""
    first = words[0].lower()
    if first in names:
        picture, words = names[first], words[1:]
    elif first in ("cam", "webcam", "me", "streamer") and settings.get("webcam"):
        picture, words = CAM, words[1:]
    elif first == "random":
        words = words[1:]
    if not picture:
        choices = [i for i, _n in critters()] if settings.get("critters", True) else []
        choices += [_custom_id(p) for p in custom_pictures(settings)]
        if not choices:
            return None
        picture = random.choice(choices)
    mood = "random"
    moods = {m: m for m in meme_moods.MOOD_IDS} | {n.lower().replace(" ", ""): m for m, n in meme_moods.MOODS}
    if words and words[0].lower() in moods:
        mood, words = moods[words[0].lower()], words[1:]
    parts = re.split(r"\s*[/|]\s*", " ".join(words), maxsplit=1)
    top, bottom = parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")
    if not (top or bottom):
        return None
    return picture, mood, top, bottom


def read_chat(api, now: float) -> None:
    """!meme lines, on the UI thread once a second (only while Critter Memes is added and its !meme is on)."""
    if not _ON or not _SETTINGS.get("chat", True):
        return
    version = FEED.version
    if version == _CHAT["version"]:
        return
    _CHAT["version"], lines = FEED.snapshot()
    if _CHAT["seen"] is None:  # what chat said before it was added isn't for it
        _CHAT["seen"] = max((line.at for line in lines), default=0.0)
        return
    settings = dict(_SETTINGS)
    newest = _CHAT["seen"]
    for line in lines:
        if line.at <= _CHAT["seen"]:
            continue
        newest = max(newest, line.at)
        message = line.message
        place = str(getattr(message, "platform", "") or "")
        if message.notice or getattr(message, "ignored", "") or place not in CHAT_PLACES \
                or not message.text.lower().startswith("!meme"):
            continue
        from sprigcast import chat_bot

        text, credit = split_credit(message.text)
        parsed = parse_command(text, settings)
        if parsed is None:
            told = HOW
        else:
            picture, mood, top, bottom = parsed
            told = from_viewer(chat_bot.viewer_key(message), str(message.user), picture, top, bottom, mood=mood,
                               place=place, now=now, api=api, credit=credit)
        chat_bot.say(f"@{message.user} {told}", (place,))
    _CHAT["seen"] = newest


def _look(api) -> None:
    try:
        read_chat(api, time.monotonic())
    except Exception:
        log.debug("critter memes: chat couldn't be read", exc_info=True)


def _timer():
    from sprigcast import community

    return community.every(1000, _look)


_TIMER = _timer()


def _show(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Critter Memes first (+ → Plugins → Critter Memes).")
    mood = str(data.get("mood") or "random")
    look = str(data.get("look") or _SETTINGS.get("look") or "classic")
    seed = random.randrange(1 << 30)
    show({"id": str(data.get("picture") or "c:moplet"), "top": clean_line(data.get("top", "")),
          "bottom": clean_line(data.get("bottom", "")), "name": str(data.get("name") or "")[:40],
          "mood": mood if mood in meme_moods.MOOD_IDS else "random", "seed": seed,
          "look": look if look in LOOK_IDS else random.Random(seed).choice(LOOK_IDS)})
    return {"queued": len(QUEUE)}


def _skip(api, data):
    with _LOCK:
        _NOW.clear()
    return {}


register_action("memes.show", "Show a meme with Critter Memes.",
                {"picture": "?c:<critter> or my:<your picture>", "top": "?top line", "bottom": "?bottom line",
                 "name": "?who made it", "mood": "?random, shocked, angry, crying, dizzy, hyped, love, sleepy, "
                 "confused, dancing or nervous", "look": "?classic, bubble or polaroid"}, _show)
register_action("memes.skip", "Take the meme on screen off now.", {}, _skip)
