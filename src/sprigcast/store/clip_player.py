"""Random Clip Player: your own Twitch clips, played one after another by SprigCast itself (no browser window,
no black box), with a small title card.

Add Random Clip Player (+ → Plugins → Random Clip Player) to the blooms it should play on, your Break and Ending
blooms say: it plays while its bloom is on screen and you're live or recording (Only while live), a clip, a
short gap (Gap), the next; it stops when the stream and recording end. Shuffled, no repeats until every clip
has played. Its sound goes to the mixer like any video.

Add Clip Title too (+ → Plugins → Clip Title) for the card that names each clip and who clipped it, for a few
seconds as it starts (Show for).

The clip plays in a sprig of its own with its frame on top: a border around the clip (Border, Border color, Border
width) joined in one shape with the box art of the game the clip is from (Cover art: which corner, or Off; Cover
size). Move or resize the sprig and the clip, its border and its cover go together. The border and cover show
while a clip plays and go between clips.

Where the clips come from: the newest Clips (20) on your Twitch channel, Shortest to Longest seconds (5 to 60),
read with the Twitch sign-in SprigCast already has. Twitch hands over a clip's video only to the channel's owner
and with its channel:manage:clips permission: if you connected Twitch before SprigCast asked for it, connect
Twitch once more in Settings › Going Live › Destinations (its status says so). Each clip is fetched on a worker just before it plays
and kept a while in SprigCast's clip folder (the newest 30, none older than a day), so nothing waits on the web.

Raider's clip (on): when someone raids you while the clip player is on air, one of the raider's most-watched clips
plays in the same frame, in Twitch's own clip player (Twitch hands other channels' clip files to nobody), with
"Raid from …" on the title card; your own clips stop for it and go on after.

Apps: {"do": "clips.next"} skips to the next clip, {"do": "clips.get"} says what's playing ({"title", "by",
"game"}).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import hashlib
import logging
import random
import threading
import time
import urllib.parse
import urllib.request
import weakref
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, moments, painted
from sprigcast.core.source import Source, register
from sprigcast.core.style import qcolor
from sprigcast.plugin_hooks import output_since
from sprigcast.sources.media import MediaSource

log = logging.getLogger(__name__)

PLUGIN = {"id": "clip_player", "name": "Random Clip Player", "version": 79, "adds": "Source",
          "platforms": ("twitch",),
          "works_with": "Twitch clips (your own channel)",
          "needs": ("The internet, to fetch your clips",),
          "about": "Your own Twitch clips, played one after another by SprigCast, in a border joined with the "
                   "game's cover art, with a title card.",
          "new": "The shortest and longest clip lengths can't cross. "
                 "Before: The clip's title stays readable when the clip is shown small. "
                 "Before: its words shrank with the clip."}

KIND = "clip_player"
TITLE_KIND = "clip_title"
FRAME_KIND = "clip_frame"
VIDEO_W, VIDEO_H = 960, 540  # the clip's box inside the frame, in the frame's own units
MARGIN = 120  # room around it for the cover to stand out past the clip's edge
FRAME_W, FRAME_H = VIDEO_W + 2 * MARGIN, VIDEO_H + 2 * MARGIN
# A new clip player starts this much quieter: Twitch clips are mastered loud, and one peaked at +1 dB and took the
# mix to 0 dB within 4 minutes (Dew, the user's stream 2026-12-13: "lower it by about 4 dB").
NEW_VOLUME_DB = -4.0
CLIP_SHARE = 0.62  # a new clip player: the clip this share of the canvas wide
COVER_PX = (285, 380)  # the box art asked of Twitch (3:4): sharp at 1080p and 1440p
CORNERS = (("bottom_right", "Bottom right"), ("bottom_left", "Bottom left"), ("top_right", "Top right"),
           ("top_left", "Top left"), ("off", "Off"))
COVER_PLACES = (("outside", "Past the Edge"), ("inside", "Inside the Corner"))
# The title on the clip itself (user 2026-12-08, mockup 175: the old card "way too bulky and not neatly placed over
# the clip"): drawn by the clip's frame, so it moves with the clip. Shown for a few seconds as each clip starts.
TITLE_STYLES = (("strip", "Lower Strip"), ("corner", "Corner Tag"), ("caption", "Joined Caption"), ("off", "Off"))
TITLE_FADE_S = 0.5
TITLE_STEPS = 6  # faded copies while it goes
INSET = 18  # inside the corner: room between the clip's edge and the cover, in the frame's units
FRAME = {"border": True, "border_color": "#a970ff", "border_width": 6, "cover_at": "bottom_right",
         "cover_size": 45, "cover_place": "inside", "title_style": "strip", "title_seconds": 6}  # the clip player's frame settings, for its frame Leaf (swapped whole)
KEEP_COVERS = 60
H = cards.H
W = 640
LIST_EVERY_S = 15 * 60.0
FAILED_AGAIN_S = 120.0
MOST_BYTES = 60 * 1024 * 1024
KEEP_FILES = 30
KEEP_S = 24 * 3600.0
TIMEOUT = 20
HOSTS = (".twitch.tv", ".twitchcdn.net", ".ttvnw.net", ".jtvnw.net", ".cloudfront.net")


def _number(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value)) if value == value else default


def cache_dir() -> Path:
    try:
        from PySide6.QtCore import QStandardPaths

        base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))
    except Exception:  # noqa: BLE001
        base = Path.home() / ".sprigcast"
    return base / "Clip player"


def allowed(url: str) -> bool:
    """Only Twitch's own video hosts, over https."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h[1:] or host.endswith(h) for h in HOSTS)


# The clips: listed, shuffled, fetched one ahead on a worker ------------------------------------------


class Pool:
    def __init__(self):
        self.lock = threading.Lock()
        self.clips: list[dict] = []  # {"id", "title", "by", "seconds", "game"}
        self.bag: list[str] = []
        self.listed_at = -1e9
        self.ready: dict | None = None  # {"path", "title", "by", "seconds", "game", "cover"}
        self.games: dict[str, tuple[str, str]] = {}  # game id -> (name, cover file or "")
        self.busy = False
        self.problem = ""
        self.wish: tuple = (20, 5.0, 60.0)

    def pick(self) -> dict | None:
        """The next clip from the shuffled bag (a new shuffle once it's empty), or None."""
        with self.lock:
            if not self.clips:
                return None
            ids = {c["id"] for c in self.clips}
            self.bag = [i for i in self.bag if i in ids]
            if not self.bag:
                self.bag = list(ids)
                random.shuffle(self.bag)
            wanted = self.bag.pop()
            return next(c for c in self.clips if c["id"] == wanted)

    def take(self) -> dict | None:
        with self.lock:
            ready, self.ready = self.ready, None
            return ready

    def want(self, settings: dict[str, Any]) -> None:
        """Fetch the next clip on a worker if none is ready (and the list, when it's old)."""
        ends = _number(settings, "shortest", 5, 1, 60), _number(settings, "longest", 60, 5, 120)
        wish = (int(_number(settings, "count", 20, 1, 100)), min(ends), max(ends))
        with self.lock:
            if self.busy or self.ready is not None:
                return
            if wish != self.wish:
                self.wish, self.listed_at = wish, -1e9
            self.busy = True
        threading.Thread(target=self._work, name="clip-player", daemon=True).start()

    def _work(self) -> None:
        from sprigcast.output import twitch_auth

        try:
            if time.monotonic() - self.listed_at >= LIST_EVERY_S:
                self._list(twitch_auth)
            clip = self.pick()
            if clip is None:
                raise LookupError("No clips on your Twitch channel fit Shortest and Longest yet.")
            path = self._fetch(twitch_auth, clip)
            game, cover = self._game(twitch_auth, clip.get("game", ""))
            with self.lock:
                self.ready, self.problem = {"path": str(path), "title": clip["title"], "by": clip["by"],
                                            "seconds": clip["seconds"], "game": game, "cover": cover}, ""
        except Exception as exc:  # noqa: BLE001 (signed out, offline, no clips: tried again later)
            log.info("clip player: couldn't get a clip ready: %s", type(exc).__name__)
            with self.lock:
                self.problem = str(exc) if isinstance(exc, (twitch_auth.TwitchAuthError, LookupError)) \
                    else "Couldn't reach Twitch."
                self.listed_at = min(self.listed_at, time.monotonic() - LIST_EVERY_S + FAILED_AGAIN_S)
            time.sleep(FAILED_AGAIN_S / 4)  # a pause before the next try
        finally:
            with self.lock:
                self.busy = False

    def _list(self, twitch_auth) -> None:
        count, shortest, longest = self.wish
        data = twitch_auth.helix_get(lambda uid: f"/clips?broadcaster_id={uid}&first={count}")
        clips = []
        for row in data.get("data") or []:
            try:
                seconds = float(row.get("duration") or 0)
            except (TypeError, ValueError):
                continue
            if row.get("id") and shortest <= seconds <= longest:
                clips.append({"id": str(row["id"]), "title": str(row.get("title") or "").strip(),
                              "by": str(row.get("creator_name") or "").strip(), "seconds": seconds,
                              "at": str(row.get("created_at") or ""), "game": str(row.get("game_id") or "")})
        clips.sort(key=lambda c: c["at"], reverse=True)
        with self.lock:
            self.clips, self.listed_at = clips[:count], time.monotonic()

    def _fetch(self, twitch_auth, clip: dict) -> Path:
        folder = cache_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (hashlib.sha256(clip["id"].encode()).hexdigest()[:24] + ".mp4")
        if path.exists() and path.stat().st_size > 0:
            path.touch()
            return path
        quoted = urllib.parse.quote(clip["id"])
        data = twitch_auth.helix_get(
            lambda uid: f"/clips/downloads?editor_id={uid}&broadcaster_id={uid}&clip_id={quoted}",
            twitch_auth.CLIPS_SCOPE)
        rows = data.get("data") or []
        url = str((rows[0] if rows else {}).get("landscape_download_url") or "")
        if not allowed(url):
            raise LookupError("Twitch didn't hand over that clip's video.")
        part = path.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(url), timeout=TIMEOUT) as response, open(part, "wb") as out:
            got = 0
            while chunk := response.read(256 * 1024):
                got += len(chunk)
                if got > MOST_BYTES:
                    raise LookupError("That clip is too big to keep.")
                out.write(chunk)
        part.replace(path)
        tidy(folder)
        return path


    def _game(self, twitch_auth, game_id: str) -> tuple[str, str]:
        """The clip's game: its name and its box art kept in the covers folder (once per game), or ("", "").
        Never stops the clip: without art it plays without a cover."""
        if not game_id or not game_id.isdigit():
            return "", ""
        known = self.games.get(game_id)
        if known is not None and (not known[1] or Path(known[1]).exists()):
            return known
        name, cover = "", ""
        try:
            data = twitch_auth.helix_get(lambda uid: f"/games?id={game_id}")
            rows = data.get("data") or []
            row = rows[0] if rows else {}
            name = str(row.get("name") or "").strip()
            url = str(row.get("box_art_url") or "").replace("{width}", str(COVER_PX[0])) \
                .replace("{height}", str(COVER_PX[1]))
            if allowed(url):
                folder = cache_dir() / "Covers"
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"{game_id}.jpg"
                if not (path.exists() and path.stat().st_size > 0):
                    with urllib.request.urlopen(urllib.request.Request(url), timeout=TIMEOUT) as response:
                        body = response.read(MOST_BYTES // 20 + 1)
                    if 0 < len(body) <= MOST_BYTES // 20:
                        part = path.with_suffix(".part")
                        part.write_bytes(body)
                        part.replace(path)
                        tidy_covers(folder)
                if path.exists():
                    path.touch()
                    cover = str(path)
        except Exception as exc:  # noqa: BLE001 (no art: the clip still plays)
            log.info("clip player: no cover art for game %s: %s", game_id, type(exc).__name__)
        self.games[game_id] = (name, cover)
        return name, cover


def tidy_covers(folder: Path) -> None:
    """Keep the KEEP_COVERS covers used most recently."""
    try:
        files = sorted(folder.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for f in files[KEEP_COVERS:]:
        try:
            f.unlink()
        except OSError:
            pass


def tidy(folder: Path, now: float | None = None) -> None:
    """Keep the newest KEEP_FILES clips, none older than KEEP_S."""
    now = time.time() if now is None else now
    try:
        files = sorted(folder.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for i, f in enumerate(files):
        try:
            if i >= KEEP_FILES or now - f.stat().st_mtime > KEEP_S:
                f.unlink()
        except OSError:
            pass
    for f in folder.glob("*.part"):
        try:
            if now - f.stat().st_mtime > 3600:
                f.unlink()
        except OSError:
            pass


POOL = Pool()
NOW: dict[str, Any] = {"title": "", "by": "", "since": -1e9, "seconds": 0.0, "game": "", "cover": ""}
HOLD = False  # Break & End Guard plays a raid clip: your own clips stop and wait until it's done


def hold(on: bool) -> None:
    """Stop your own clips while another clip plays (Break & End Guard's raid clip), so two never overlap."""
    global HOLD
    HOLD = bool(on)
# (the clip playing, swapped whole)


# The player: a video file whose file changes clip by clip ---------------------------------------------


FRAME_FROM: dict[str, Any] = {}  # the player's settings, for its frame's Preview
_FRAMES: weakref.WeakSet = weakref.WeakSet()  # the frames running


@register(KIND)
class ClipPlayerSource(MediaSource):
    label = "Random Clip Player"
    defaults = {**MediaSource.defaults, "path": "", "loop": False, "restart_on_show": False, "clear_on_end": True,
                "count": 20, "shortest": 5, "longest": 60, "gap": 5, "only_live": True,
                "border": True, "border_color": "#a970ff", "border_width": 6, "cover_at": "bottom_right",
                "cover_size": 45, "cover_place": "inside", "raid_clips": True,
                "title_style": "strip", "title_seconds": 6,
                "monitor": True}  # Stream + me: you hear your clips too (user 2026-12-07: "does not play sounds")
    choices = {"cover_at": CORNERS, "cover_place": COVER_PLACES, "title_style": TITLE_STYLES}
    ranges = {"border_width": (0, 30, 1, " px"), "cover_size": (20, 80, 1, "%"), "title_seconds": (2, 60, 1, "s"),
              "speed": (0.25, 2.0, 0.25, "×")}  # (user 2026-12-24) decimal sliders
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Clips", ("path", "count", "shortest", "longest", "gap", "speed", "raid_clips")),
        ("Playing", ("only_live", "play_on_start", "restart_on_show", "loop", "clear_on_end", "hw_decode")),
        ("Border", ("border_width", "border_color")),
        ("Cover Art", ("cover_at", "cover_place", "cover_size")),  # (user 2026-12-10: Cover Place was missed on Title)
        ("Title", ("title_style", "title_seconds")),
    )
    card_switches = {"Border": "border"}
    shows_when = {"border_width": ("border", (True,)), "border_color": ("border", (True,)),
                  "cover_size": ("cover_at", ("bottom_right", "bottom_left", "top_right", "top_left")),
                  "cover_place": ("cover_at", ("bottom_right", "bottom_left", "top_right", "top_left")),
                  "title_seconds": ("title_style", ("strip", "corner", "caption"))}
    least_most = (("shortest", "longest"),)
    units = {"shortest": "s", "longest": "s", "gap": "s", "speed": "×", "title_seconds": "s"}
    labels = {"title_style": "Title Style", "title_seconds": "Show Title For", "count": "Clips to Pick From",
              "shortest": "Shortest Clip", "longest": "Longest Clip", "gap": "Gap Between Clips",
              "raid_clips": "Play a Raider's Clip", "only_live": "Only While Live", "border": "Show Border",
              "cover_at": "Corner", "monitor": "You Hear It Too"}
    # (user 2026-12-22 "with this style") the 3-step page; file path and decoding stay under More
    # (user 2026-12-27 "Looks good" on Petal's plugins12) Quick Start holds what you set first; the rest is under More
    steps = (("Quick Start", ("count", "shortest", "longest", "gap", "raid_clips", "only_live")),
             ("Title and Cover", ("title_style", "title_seconds", "cover_at", "cover_place", "cover_size", "border",
                                  "border_width", "border_color")),
             ("Playing", ("speed", "monitor")))
    step_bars = {"title_style": "Title", "cover_at": "Cover Art", "border": "Border"}
    # (Petal 12-31) a clip player picks its own file and always plays it once: these do nothing here, kept as saved
    unshown = ("path", "loop", "restart_on_show", "clear_on_end", "play_on_start", "hw_decode")
    step_platforms = {"Quick Start": "twitch"}
    hints = {"count": "Picked From Your Most Watched Clips", "raid_clips": "When Someone Raids, One of Their Clips Plays"}
    place_new = staticmethod(lambda collection, scene, config: place_clip_player(collection, scene, config))

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """(Dew's sweep 54) the Preview's Simulate: a clip of yours with its title, or a raider's clip."""
        return [("twitch:clip", "Clip Plays", "twitch"), ("twitch:raid", "Raider's Clip", "twitch")]

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """The clip's frame and the game's cover in their corner, round a stand-in clip (the pop-up's Preview).
        simulation "twitch:raid": a raider's clip, its RAID chip and no box art; "twitch:clip": another of yours."""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QLinearGradient

        from sprigcast.community import sample_art

        image, p = painted.canvas(FRAME_W, FRAME_H, detail)
        shade = QLinearGradient(MARGIN, MARGIN, MARGIN + VIDEO_W, MARGIN + VIDEO_H)
        shade.setColorAt(0, QColor("#1d3b2e"))
        shade.setColorAt(1, QColor("#0d1613"))
        p.fillRect(QRectF(MARGIN + 4, MARGIN + 4, VIDEO_W - 8, VIDEO_H - 8), shade)
        if simulation == "twitch:raid":
            cover, title = "", ("Barely made it out of the swamp", "Raid from Moplet · Clipped by Moplet", True)
        elif simulation == "twitch:clip":
            cover, title = sample_art("pumpkit"), ("That Was So Close", "Clipped by Hootlet", False)
        else:
            cover, title = sample_art("pumpkit"), ("Moplet's perfect no-hit run on the final boss",
                                                   "Clipped by Kettlekit", False)
        frame = paint_frame(frame_settings({**cls.defaults, **settings}), cover, detail, title)
        p.drawImage(QRectF(0, 0, FRAME_W, FRAME_H), frame)
        p.end()
        return image

    def simulate(self, simulation: str) -> bool:
        """A stand-in clip in its frame for a few seconds (ClipFrameSource): no clip is fetched or played."""
        FRAME_FROM.clear()
        FRAME_FROM.update(self.settings)
        return any([frame.simulate(simulation.replace("twitch:", "moment:")) for frame in list(_FRAMES)])

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, {**settings, "path": "", "loop": False, "clear_on_end": True})
        globals()["FRAME"] = frame_settings(settings)
        self._clip_path = ""
        self._ended_at: float | None = None
        self._skip = False

    def update(self, settings: dict[str, Any]) -> None:
        # The garden keeps no file: the clip playing stays when its other settings change.
        super().update({**settings, "path": self._clip_path, "loop": False, "clear_on_end": True})
        globals()["FRAME"] = frame_settings(settings)

    def skip(self) -> None:
        self._skip = True

    def video_frame(self) -> np.ndarray | None:
        self._step()
        return super().video_frame()

    def engine_tick(self) -> None:
        """The new engine shows the player's pictures itself and calls only this, never video_frame: the next
        clip is picked and started here too. Without it no clip ever played on the new engine (Dew, build 48:
        a 71 s recording on the BRB bloom, no clip, no word why)."""
        super().engine_tick()  # (the player's state first: the step reads it, and its status word wins)
        self._step()

    def _step(self) -> None:
        """Once a frame on the render thread: the clip ends, waits its gap, and the next one starts."""
        settings = self.settings
        live = (output_since("stream") is not None or output_since("record") is not None
                or not settings.get("only_live", True))
        now = time.monotonic()
        if not live and self._clip_path:  # the stream (and recording) ended: the clip stops with it
            self.stop_playing()
            self._clip_path, self._ended_at = "", now
            globals()["NOW"] = {**NOW, "since": -1e9}
        if HOLD:
            if self._clip_path:
                self.stop_playing()
                self._clip_path, self._ended_at = "", now
                globals()["NOW"] = {**NOW, "since": -1e9}  # the border, cover and title go too
            self.status = "waits while the raid clip plays"
            return
        playing = bool(self._clip_path) and self.recent_state() in ("playing", "paused") and not self._skip
        if not playing:
            if self._ended_at is None:
                self._ended_at = now if self._clip_path else -1e9
            if live:
                POOL.want(settings)
                gap = 0.0 if self._skip else _number(settings, "gap", 5, 0, 120)
                if now - self._ended_at >= gap:
                    ready = POOL.take()
                    if ready is not None:
                        self._skip, self._ended_at = False, None
                        self._clip_path = ready["path"]
                        globals()["NOW"] = {"title": ready["title"], "by": ready["by"], "since": now,
                                            "seconds": float(ready.get("seconds") or 0),
                                            "game": ready.get("game", ""), "cover": ready.get("cover", "")}
                        super().update({**self.settings, "path": self._clip_path})
        self.status = POOL.problem or ("ok" if live else "waits until you're live or recording")


# The title card ------------------------------------------------------------------------------------------


EYEBROW = "Clip"  # (user 2026-12-06, plugin looks redesign) the card's top line


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small, badge="clip", eyebrow=EYEBROW)
    return cards.paint(cards.house(shown, look, 22, 36), shown, detail=detail, look=look)


def title_words(now: dict[str, Any]) -> tuple[str, str]:
    if now.get("raid"):
        return now["title"] or "A clip", f"Raid from {now['by']}"
    return now["title"] or "A clip", f"Clipped by {now['by']}" if now["by"] else ""


@register(TITLE_KIND)
class ClipTitleSource(Source):
    label = "Clip Title"
    defaults = {"show_for": 4.5, "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#a970ff",
                "font": "", "text_scale": 100, "corners": "leaf", "custom_look": ""}
    # (Thyme's plugin check 2026-12-25) the same step page as every plugin, not the old Settings | Style tabs
    steps = (("How Long It Shows", ("show_for",)), ("Pick a Look", ()))
    labels = {"show_for": "Show For"}
    units = {"show_for": "s"}
    ranges = {"show_for": (1.0, 15.0, 0.5, "s")}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "bottom_left"
    own_sprig_height = 0.12
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """A clip's title card (the pop-up's Preview)."""
        from sprigcast.community import SAMPLE_NAMES

        return paint_fitted("That Was So Close", f"Clipped by {SAMPLE_NAMES[0]}", {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        self._w = W
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings, now = self.settings, NOW
        if time.monotonic() - now["since"] >= _number(settings, "show_for", 4.5, 1, 60):
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        big, small = title_words(now)
        key = (big, small, now["since"], cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


# The frame: the clip's border joined with the game's cover art ------------------------------------------


def frame_settings(settings: dict[str, Any]) -> dict[str, Any]:
    at = str(settings.get("cover_at") or "bottom_right")
    return {"border": bool(settings.get("border", True)), "border_color": str(settings.get("border_color") or "#a970ff"),
            "border_width": _number(settings, "border_width", 6, 0, 30),
            "cover_at": at if at in dict(CORNERS) else "bottom_right",
            "cover_size": _number(settings, "cover_size", 45, 20, 80),
            "cover_place": "outside" if settings.get("cover_place") == "outside" else "inside",
            "title_style": str(settings.get("title_style") or "strip") if str(settings.get("title_style") or "strip")
            in dict(TITLE_STYLES) else "strip",
            "title_seconds": _number(settings, "title_seconds", 6, 2, 60)}


def cover_rect(at: str, size: float, edge: float, place: str = "outside") -> tuple[float, float, float, float] | None:
    """(x, y, w, h) of the cover in the frame's units: size % of the clip's height tall, 3:4, standing out past
    the clip's corner `at` (as far as the margin lets it), or with place "inside" within the clip's corner, so a
    layout cropped to the clip keeps all of it (user 2026-12-06: the BRB's Clips group cut it), or None (Off)."""
    if at == "off":
        return None
    h = VIDEO_H * size / 100
    w = h * 3 / 4
    if place == "inside":
        out_x = out_y = -(edge / 2 + INSET)
    else:
        room = MARGIN - edge / 2 - 2
        out_x, out_y = min(room, w * 0.35), min(room, h * 0.25)
    x = MARGIN + VIDEO_W + out_x - w if "right" in at else MARGIN - out_x
    y = MARGIN + VIDEO_H + out_y - h if "bottom" in at else MARGIN - out_y
    return x, y, w, h


def _fit_font(text: str, px: float, weight, room: float, least: float):
    """A Nunito font for `text` at `px`, made smaller (down to `least`) until it fits `room`."""
    from PySide6.QtGui import QFont, QFontMetricsF

    font = QFont(cards.FAMILIES)
    font.setWeight(weight)
    font.setPixelSize(round(px))
    while font.pixelSize() > least and QFontMetricsF(font).horizontalAdvance(text) > room:
        font.setPixelSize(font.pixelSize() - 1)
    return font


def _chip(p, x: float, y: float, h: float, word: str, fill, ink):
    """The small CLIP / RAID chip; returns its width."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    font = QFont(cards.FAMILIES)
    font.setWeight(QFont.Weight.Black)
    font.setPixelSize(round(h * 0.62))
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 112)
    w = _wide_chip(word, h)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill))
    p.drawRoundedRect(QRectF(x, y, w, h), h * 0.3, h * 0.3)
    p.setFont(font)
    p.setPen(QColor(ink))
    p.drawText(QRectF(x, y, w, h), Qt.AlignmentFlag.AlignCenter, word)
    return w


def _wide_chip(word: str, h: float) -> float:
    """How wide _chip draws it."""
    from PySide6.QtGui import QFont, QFontMetricsF

    font = QFont(cards.FAMILIES)
    font.setWeight(QFont.Weight.Black)
    font.setPixelSize(round(h * 0.62))
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 112)
    return QFontMetricsF(font).horizontalAdvance(word) + h * 0.9


def _wide(words: str, size: int, weight) -> float:
    from PySide6.QtGui import QFont, QFontMetricsF

    font = QFont(cards.FAMILIES)
    font.setWeight(weight)
    font.setPixelSize(size)
    return QFontMetricsF(font).horizontalAdvance(words) if words else 0.0


def _ink_for(colour):
    """White or near-black, whichever reads better on the border's colour (white on Twitch's purple is 3.3 to 1)."""
    from PySide6.QtGui import QColor

    def light(c) -> float:
        r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                   for v in (c.redF(), c.greenF(), c.blueF()))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    dark, white = QColor("#100b1a"), QColor("#ffffff")
    on = light(colour)
    return white if 1.05 / (on + 0.05) >= (on + 0.05) / (light(dark) + 0.05) else dark


def _one_line(words: str, font, room: float) -> str:
    """Who clipped it, on one line: two long names end with "…" instead of a second line cut at the edge."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF

    return QFontMetricsF(font).elidedText(words, Qt.TextElideMode.ElideRight, room)


def _two_lines(words: str, font, room: float) -> tuple[str, int]:
    """The title on one line or two, a longer one ended with "…" (it ran over the strip's edges)."""
    from PySide6.QtGui import QFontMetricsF

    from sprigcast.core.people_card import wrap_words

    metrics = QFontMetricsF(font)
    if metrics.horizontalAdvance(words) <= room:
        return words, 1
    rows = wrap_words(words, metrics, room, 2)
    return "\n".join(rows), len(rows)


def title_grow(detail: float, style: str) -> float:
    """(Petal 12-31) how much bigger the title is drawn on a clip shown small: its words were 29 px of a 960 px clip
    at any size, 14 px on one half as big. They stay near 24 px on the canvas until they'd take too much of the clip."""
    most = 1.4 if style == "caption" else 1.7  # (a caption hangs under the clip: two lines still fit there)
    return round(max(1.0, min(most, 24.0 / (29.0 * max(0.1, detail)))), 2)


def _paint_title(p, look: dict[str, Any], title: tuple[str, str, bool], cover_box, art, edge: float,
                 grow: float = 1.0) -> None:
    """The clip's title on the clip itself, in the picked style (mockup 175). grow: title_grow; everything below is
    laid out in units that much bigger."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainterPath

    big, small, raid = title
    style = look.get("title_style", "strip")
    chip_word = "RAID" if raid else "CLIP"
    p.scale(grow, grow)
    wide, tall, edge = VIDEO_W / grow, VIDEO_H / grow, edge / grow
    cover_box = tuple(v / grow for v in cover_box) if cover_box else cover_box
    left = top = MARGIN / grow
    right, bottom = left + wide, top + tall
    turn = 12 / grow  # the clip's rounded corner
    flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    if style == "strip":
        x0, x1 = left, right
        if cover_box and cover_box[1] + cover_box[3] > bottom - 90:  # a cover in a bottom corner: stop short of it
            if "right" in look["cover_at"]:
                x1 = min(x1, cover_box[0] - 10)
            else:
                x0 = max(x0, cover_box[0] + cover_box[2] + 10)
        pad = 22
        # who clipped it goes under the title on a small clip, or when the two don't fit beside each other
        beside = x1 - x0 - 2 * pad - 26 * 3 - 24 - min(300.0, _wide(small, 22, QFont.Weight.ExtraBold))
        under = bool(small) and (grow > 1.1 or _wide(big, 22, QFont.Weight.Black) > beside)
        small_font = _fit_font(small, 20 if under else 22, QFont.Weight.ExtraBold,
                               x1 - x0 - 2 * pad - 92 if under else 300, 18 if grow > 1.1 else 16)
        small = _one_line(small, small_font, x1 - x0 - 2 * pad - 92 if under else 300)
        small_w = QFontMetricsF(small_font).horizontalAdvance(small) if small else 0.0
        chip_h = 26
        room = x1 - x0 - 2 * pad - chip_h * 3 - (12 if under else small_w + 24)
        title_font = _fit_font(big, 29, QFont.Weight.Black, room, 22)
        big, lines = _two_lines(big, title_font, room)
        h = 62 + (lines - 1) * 34 + (24 if under else 0)
        shade = QLinearGradient(0, bottom - h - 26, 0, bottom)
        shade.setColorAt(0, QColor(10, 14, 12, 0))
        shade.setColorAt(0.45, QColor(10, 14, 12, 204))
        shade.setColorAt(1, QColor(10, 14, 12, 240))
        area = QPainterPath()
        area.addRect(QRectF(left, bottom - h - 26, wide, h + 26))  # the whole width: a cover is drawn over it
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(left, top, wide, tall), turn, turn)
        p.fillPath(area.intersected(clip), QBrush(shade))
        mid = bottom - h / 2 - 2
        cw = _chip(p, x0 + pad, mid - chip_h / 2, chip_h, chip_word, "#f4cc63" if raid else "#4fd88f",
                   "#3a2a00" if raid else "#07130d")
        tx = x0 + pad + cw + 14
        p.setFont(title_font)
        p.setPen(QColor("#f2f7f3"))
        p.drawText(QRectF(tx, mid - h / 2 + 6, room + 4, h - (36 if under else 12)), flags, big)
        if under:
            p.setFont(small_font)
            p.setPen(QColor("#bfd8cb"))
            p.drawText(QRectF(tx, mid + h / 2 - 36, room + 4, 26), flags, small)
        elif small:
            p.setFont(small_font)
            p.setPen(QColor("#bfd8cb"))
            p.drawText(QRectF(x1 - pad - small_w - 2, mid - 20, small_w + 4, 40),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, small)
        return
    if style == "corner":
        on_right = look["cover_at"] == "top_left" and cover_box is not None
        most = wide * 0.7
        title_font = _fit_font(big, 25, QFont.Weight.Black, most - 120, 19)
        small_font = _fit_font(small, 19, QFont.Weight.ExtraBold, most - 120, 15)
        small = _one_line(small, small_font, most - 102)
        tm, sm = QFontMetricsF(title_font), QFontMetricsF(small_font)
        text_w = min(most - 100, max(tm.horizontalAdvance(big), sm.horizontalAdvance(small)) + 2)
        big, lines = _two_lines(big, title_font, text_w)
        box_w, box_h = 50, 66
        h = max(box_h + 20, 22 + lines * tm.height() + (sm.height() if small else 0))
        w = 10 + box_w + 14 + text_w + 20
        x = right - 20 - w if on_right else left + 20
        y = top + 20
        p.setPen(QColor(255, 255, 255, 31))
        p.setBrush(QColor(10, 14, 12, 230))
        p.drawRoundedRect(QRectF(x, y, w, h), 20, 20)
        art_box = QRectF(x + 10, y + (h - box_h) / 2, box_w, box_h)
        p.setPen(Qt.PenStyle.NoPen)
        if art is not None and not art.isNull():
            path = QPainterPath()
            path.addRoundedRect(art_box, 8, 8)
            p.save()
            p.setClipPath(path)
            k = max(box_w / art.width(), box_h / art.height())
            p.drawImage(QRectF(art_box.center().x() - art.width() * k / 2, art_box.center().y() - art.height() * k / 2,
                               art.width() * k, art.height() * k), art)
            p.restore()
        else:
            colour = qcolor(look.get("border_color") or "#a970ff")
            p.setBrush(colour if colour.isValid() else QColor("#a970ff"))
            p.drawRoundedRect(art_box, 8, 8)
            c = art_box.center()  # no box art (a raider's clip): a play mark in the clip's colour
            from PySide6.QtCore import QPointF
            from PySide6.QtGui import QPolygonF

            p.setBrush(QColor("#ffffff"))
            p.drawPolygon(QPolygonF([QPointF(c.x() - 8, c.y() - 12), QPointF(c.x() - 8, c.y() + 12),
                                     QPointF(c.x() + 12, c.y())]))
        tx = art_box.right() + 14
        text_h = lines * tm.height() + (sm.height() if small else 0)
        ty = y + (h - text_h) / 2
        p.setFont(title_font)
        p.setPen(QColor("#f2f7f3"))
        p.drawText(QRectF(tx, ty, text_w + 4, lines * tm.height() + 2), flags, big)
        if small:
            p.setFont(small_font)
            p.setPen(QColor("#f4cc63") if raid else QColor("#bfd8cb"))
            p.drawText(QRectF(tx, ty + lines * tm.height(), text_w + 4, sm.height() + 2), flags, small)
        return
    if style == "caption":  # a tab grown out of the clip's own border
        colour = qcolor(look.get("border_color") or "#a970ff")
        if not colour.isValid() or not look["border"]:
            colour = QColor("#a970ff")
        on_right = look["cover_at"] == "bottom_left" and cover_box is not None and look.get("cover_place") != "inside"
        if look["cover_at"] == "bottom_right" and cover_box is not None and look.get("cover_place") != "inside":
            most = cover_box[0] - left - 16
        elif on_right:
            most = right - (cover_box[0] + cover_box[2]) - 16
        else:
            most = wide
        chip_h = 26
        full = most + (edge if most == wide else edge / 2)  # the tab's most: right to the clip's own border
        around = 18 + _wide_chip(chip_word, chip_h) + 14 + 22  # what isn't words
        # who clipped it goes under the title on a small clip or beside a long title, as on the strip
        under = bool(small) and (grow > 1.1 or _wide(big, 22, QFont.Weight.Black) > full - around - 12 - min(
            300, most * 0.4, _wide("· " + small, 20, QFont.Weight.ExtraBold)))
        beside = 0.0 if under else min(300, most * 0.4)  # else beside it; the title keeps the larger part
        small_font = _fit_font(small if under else "· " + small, 20, QFont.Weight.ExtraBold,
                               full - around if under else beside, 18 if grow > 1.1 else 15)
        small_text = "" if not small else _one_line(small, small_font, full - around) if under else \
            _one_line("· " + small, small_font, beside)
        title_font = _fit_font(big, 26, QFont.Weight.Black, full - around if under else max(120, most - 260), 19)
        tm, sm = QFontMetricsF(title_font), QFontMetricsF(small_font)
        small_w = sm.horizontalAdvance(small_text) + 2 if small else 0.0
        gap = 12 + small_w if small and not under else 0.0
        title_w = min(tm.horizontalAdvance(big) + 2, full - around - gap)
        if under and 44 + 2 * tm.height() + sm.height() - tm.height() > MARGIN / grow - edge / 2:
            # one line each: a third wouldn't stay in the room under the clip
            big, lines = _one_line(big, title_font, title_w + 1), 1
        else:
            big, lines = _two_lines(big, title_font, title_w + 1)
        text_w = max(title_w, small_w) if under else title_w + gap
        h = 48 + (lines - 1) * tm.height() + (sm.height() - 4 if under else 0)
        w = min(full, around + text_w)
        x = right + edge / 2 - w if on_right else left - edge / 2
        y = bottom + edge / 2 - 1
        tab = QPainterPath()
        tab.addRoundedRect(QRectF(x, y - 14, w, h + 14), 14, 14)
        cut = QPainterPath()
        cut.addRect(QRectF(x - 2, y - 16, w + 4, 16))
        inside = QPainterPath()
        inside.addRoundedRect(QRectF(left + edge / 2, top + edge / 2, wide - edge, tall - edge),
                              max(0, turn - edge / 2), max(0, turn - edge / 2))
        shape = tab.subtracted(cut)
        for at_left in (True, False):  # the clip's rounded corners over the tab: filled, so frame and tab read as one
            if (x if at_left else -x - w) > (left if at_left else -right):
                continue  # the tab doesn't reach this corner
            corner = QPainterPath()
            corner.addRect(QRectF(x if at_left else x + w - 14 - edge, bottom - 14, 14 + edge, 14 + edge / 2))
            shape = shape.united(corner.subtracted(inside))
        p.fillPath(shape, colour)
        ink = _ink_for(colour)
        mid = y + h / 2
        cw = _chip(p, x + 18, mid - chip_h / 2, chip_h, chip_word, ink, colour)
        tx = x + 18 + cw + 14
        p.setFont(title_font)
        p.setPen(ink)
        p.drawText(QRectF(tx, y + 4, title_w + 2, h - 8 - (sm.height() - 4 if under else 0)), flags, big)
        if small:
            p.setFont(small_font)
            if under:
                p.drawText(QRectF(tx, y + h - sm.height() - 8, small_w + 2, sm.height()), flags, small_text)
            else:
                p.drawText(QRectF(tx + title_w + 12, y, small_w + 2, h), Qt.AlignmentFlag.AlignLeft |
                           Qt.AlignmentFlag.AlignVCenter, small_text)


def paint_frame(look: dict[str, Any], cover: str, detail: float = 1.0, title: tuple | None = None,
                fade: float = 1.0):
    """The border around the clip, joined in one outline with the cover in its corner, and the cover's art; with
    `title` (big, small, raid) the clip's title on it in the picked style, `fade` see-through as it goes."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainterPath, QPen

    image, p = painted.canvas(FRAME_W, FRAME_H, detail)
    try:
        edge = float(look["border_width"]) if look["border"] else 0.0
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(MARGIN, MARGIN, VIDEO_W, VIDEO_H), 12, 12)
        shape = QPainterPath(clip)
        box = cover_rect(look["cover_at"], look["cover_size"], edge, look.get("cover_place", "inside"))
        art = QImage(cover) if (box and cover) else QImage()
        if title is not None and look.get("title_style", "strip") != "off":
            p.save()
            p.setOpacity(max(0.0, min(1.0, fade)))
            _paint_title(p, look, title, box if box and not art.isNull() else None, art if cover else None, edge,
                         title_grow(detail, look.get("title_style", "strip")))
            p.restore()
        art_shape = QPainterPath()
        if box and not art.isNull():
            art_shape.addRoundedRect(QRectF(*box), 10, 10)
            shape = shape.united(art_shape)
            p.save()
            p.setClipPath(art_shape)
            k = max(box[2] / art.width(), box[3] / art.height())  # fill it, cropped, never stretched
            w, h = art.width() * k, art.height() * k
            p.drawImage(QRectF(box[0] + (box[2] - w) / 2, box[1] + (box[3] - h) / 2, w, h), art)
            p.restore()
        if edge > 0:
            colour = qcolor(look["border_color"])
            pen = QPen(colour if colour.isValid() else QColor("#a970ff"), edge)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape.simplified())  # one outline round the clip and the cover together
            if not art_shape.isEmpty():
                p.drawPath(art_shape)  # and the cover's own edge where it lies over the clip
    finally:
        p.end()
    return image


def title_step(now: dict[str, Any], look: dict[str, Any], clock: float) -> int:
    """How much of the clip's title shows now: TITLE_STEPS whole, fewer while it fades at the end, 0 gone. Only a
    handful of pictures a clip: still for its seconds, then TITLE_STEPS faded ones."""
    if look.get("title_style", "strip") == "off" or not frame_shows(now, clock):
        return 0
    left = float(look.get("title_seconds", 6)) + TITLE_FADE_S - (clock - now["since"])
    if left <= 0:
        return 0
    return min(TITLE_STEPS, max(1, int(left / TITLE_FADE_S * TITLE_STEPS) + 1))


def frame_shows(now: dict[str, Any], clock: float) -> bool:
    """A clip playing now (its length, or a minute when Twitch didn't say)."""
    return clock - now["since"] < (now.get("seconds") or 60.0)


@register(FRAME_KIND)
class ClipFrameSource(Source):
    """The clip player's frame (its border and cover), on top of it in its sprig. Its look is the clip player's
    settings (Border, Cover art ...)."""

    label = "Clip Frame"
    menu_hidden = True  # the clip player adds it; it isn't added by itself
    defaults: dict[str, Any] = {}
    settings_in = KIND  # (Petal 12-31) its Settings opens the clip player's, not "no settings to edit"
    sleeps = True
    keeps_picture = True
    sharp = True
    channel_order = painted.Frame.channel_order

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        _FRAMES.add(self)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden = False
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return FRAME_W, FRAME_H

    def set_detail(self, detail: float) -> None:
        super().set_detail(detail)
        grow = title_grow(detail, FRAME.get("title_style", "strip"))
        if grow != 1.0:
            log.info("clip player: shown at %.2f of its size, its title is drawn %.2f times as big", detail, grow)

    def sleep(self) -> None:
        self._frame.release()

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The frame round a clip that isn't playing (Build's sample): its border and cover in the player's look.
        It had none, so Build drew a plain "Shows here when it has something" box over the clip's sample (Dew's
        app sweep, 12-08)."""
        from PySide6.QtCore import QRectF

        from sprigcast.community import sample_art

        image, p = painted.canvas(FRAME_W, FRAME_H, detail)
        frame = paint_frame(dict(FRAME), sample_art("pumpkit"), detail,
                            ("Moplet's perfect no-hit run on the final boss", "Clipped by Kettlekit", False))
        p.drawImage(QRectF(0, 0, FRAME_W, FRAME_H), frame)
        p.end()
        return image

    def video_frame(self) -> np.ndarray | None:
        now, look = NOW, FRAME
        clock = time.monotonic()
        step = title_step(now, look, clock)
        if not frame_shows(now, clock) or not (look["border"] or (now.get("cover") and look["cover_at"] != "off")
                                               or step):
            if self._hidden:
                return None
            self._hidden = True
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(FRAME_W, FRAME_H)
        self._hidden = False
        title = (*title_words(now), bool(now.get("raid"))) if step else None
        key = (now.get("cover", ""), now["since"], tuple(sorted(look.items())), self.detail, step)
        return self._card.picture(key, paint_frame, dict(look), now.get("cover", ""), self.detail, title,
                                  step / TITLE_STEPS)


def place_clip_player(collection, scene, config) -> None:
    """A new clip player: a sprig of its own on top of what's being edited, the clip in it with its frame over it,
    so the clip, its border and its cover move and resize as one."""
    from sprigcast.core.scene import PART_KIND, Scene, SceneItem, SourceConfig

    config.settings.setdefault("volume_db", NEW_VOLUME_DB)
    frame = SourceConfig(id=collection.new_source_id(FRAME_KIND), kind=FRAME_KIND, name=f"{config.name} frame",
                         settings={})
    collection.sources.append(frame)

    def items(canvas_id: str) -> list:
        canvas = collection.canvas(canvas_id)
        w = canvas.width * CLIP_SHARE if canvas.width >= canvas.height else canvas.width * 0.86
        k = w / VIDEO_W
        h = VIDEO_H * k
        x, y = (canvas.width - w) / 2, (canvas.height - h) / 2
        return [SceneItem(source=config.id, x=x, y=y, bounds="fit", bounds_size=(w, h)),
                SceneItem(source=frame.id, x=x - MARGIN * k, y=y - MARGIN * k, scale=k)]

    blooms = collection.linked_with(scene.id) if scene.kind == "show" else [scene]
    part = Scene(id=collection.new_id("part"), name=config.name, canvas=scene.canvas, kind="part",
                 items=items(scene.canvas))
    collection.scenes.append(part)
    part.folder = collection.plugins_folder(scene.canvas).id  # filed with every plugin's sprig (user 2026-12-05)
    for bloom in blooms[1:]:
        if bloom.canvas != scene.canvas:
            shape = collection.add_shape(part, bloom.canvas, collection.new_id("part"))
            shape.items = items(bloom.canvas)
    for bloom in blooms:
        placement = SourceConfig(id=collection.new_id("part-src"), kind=PART_KIND, name=config.name,
                                 settings={"scene": part.id})
        collection.sources.append(placement)
        bloom.items.append(SceneItem(source=placement.id))  # last is on top


# Apps -----------------------------------------------------------------------------------------------------


def _players(api) -> list:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Random Clip Player first (+ → Plugins → Random Clip Player).")
    engine = getattr(api.host, "engine", None)
    running = getattr(engine, "_sources", {}) if engine is not None else {}
    return [p for p in (running.get(s.id) for s in api.col.sources if s.kind == KIND) if isinstance(p, ClipPlayerSource)]


def _next(api, data):
    for player in _players(api):
        player.skip()
    return _get(api, {})


def _get(api, data):
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Random Clip Player first (+ → Plugins → Random Clip Player).")
    now = NOW
    return {"title": now["title"] or None, "by": now["by"] or None, "game": now.get("game") or None,
            "problem": POOL.problem or None}


register_action("clips.next", "Skip to the next clip.", {}, _next)
register_action("clips.get", "The clip playing: its title, who clipped it and its game.", {}, _get)



# A raider's clip: someone raids you, one of their clips plays in the clip player's frame ----------------------
# (user 2026-12-05: SprigCast's clip player to take over from StreamBridge's Raid Scout)

RAIDER_CLIP_NAME = "Raider's clip"
LOOK_EVERY_MS = 1000
_raider: dict[str, Any] = {}  # {"source", "blooms", "until"} while a raider's clip shows
_later: list = []  # jobs for the window's thread, from the worker that finds the clip
_later_lock = threading.Lock()


def raid_from(message) -> tuple[str, str] | None:
    """(raider's channel id, name) when a chat message is Twitch announcing a raid on you, else None."""
    if getattr(message, "platform", "") != "twitch" or not getattr(message, "notice", False):
        return None
    if getattr(message, "event", "") != "raid" or not getattr(message, "user_id", ""):
        return None
    return str(message.user_id), str(message.user or "")


def _wanting(api) -> list:
    """The clip players with Raider's clip on that are on air now."""
    from sprigcast.plugin_hooks import on_air_sources

    shown = on_air_sources(api.col)
    return [s for s in api.col.sources
            if s.kind == KIND and s.id in shown and (s.settings or {}).get("raid_clips", True)]


def heard(api, message) -> None:
    """A chat message on the window's thread: a raid while a clip player is on air fetches one of the raider's
    clips on a worker, then shows it."""
    raid = raid_from(message)
    if raid is None or api is None or not _wanting(api):
        return
    if output_since("stream") is None:
        return
    user_id, name = raid

    def job() -> None:
        from sprigcast.output import twitch_auth

        try:
            clip = twitch_auth.raid_clip(user_id)
        except Exception as exc:  # noqa: BLE001 (no clip: your own clips go on)
            log.info("clip player: no clip of the raider: %s", exc)
            return
        if not clip:
            log.info("clip player: the raider has no clips of 60 s or less")
            return
        with _later_lock:
            _later.append(lambda: show_raider_clip(api, clip, name))

    threading.Thread(target=job, name="sprigcast-raider-clip", daemon=True).start()


def _player_blooms(api) -> list:
    """The blooms on air now that hold a clip player with Raider's clip on (in a sprig too), by their layout."""
    wanted = {s.id for s in _wanting(api)}
    out = []
    for bloom_id in {b for b in (api.col.active_scenes or {}).values() if b}:
        try:
            shapes = api.layout_get({"bloom": bloom_id, "flat": True}).get("shapes") or {}
        except ApiError:
            continue
        if any(row.get("kind") == KIND and (row.get("source") in wanted or not row.get("source"))
               for info in shapes.values() for row in info.get("items") or []):
            out.append(bloom_id)
    return out


def show_raider_clip(api, clip: dict, name: str) -> None:
    """The raider's clip in a browser leaf called Raider's clip, fitted where the clip player sits, while your own
    clips wait; the title card says who raided."""
    from sprigcast.output import clip_page

    blooms = _player_blooms(api)
    if not blooms:
        return
    address = clip_page.url(clip["id"])
    source = next((s for s in api.col.sources if s.name == RAIDER_CLIP_NAME and s.kind == "browser"), None)
    try:
        if source is None:
            made = api.source_new({"name": RAIDER_CLIP_NAME, "kind": "browser",
                                   "settings": {"url": address, "width": 1280, "height": 720,
                                                "audio_to_mixer": True, "monitor": True}})
            source_id = str(made.get("id") or made.get("source") or "")
        else:
            source_id = source.id
            api.source_set({"source": source_id, "settings": {"url": address}})
        for bloom_id in blooms:
            try:
                api.item_show({"item": source_id, "bloom": bloom_id})
            except ApiError:
                api.item_add({"source": source_id, "bloom": bloom_id})
            fit_to_player(api, bloom_id, source_id)
    except ApiError as exc:
        log.info("clip player: the raider's clip didn't show: %s", exc.message)
        return
    hold(True)
    globals()["NOW"] = {"title": str(clip.get("title") or ""), "by": name, "since": time.monotonic(),
                        "seconds": float(clip.get("seconds") or 30), "game": "", "cover": "", "raid": True}
    _raider.update({"source": source_id, "blooms": blooms,
                    "until": time.monotonic() + float(clip.get("seconds") or 30) + 3})
    log.info("clip player: playing a clip of the raider (%.0f s)", float(clip.get("seconds") or 30))


def fit_to_player(api, bloom_id: str, source_id: str) -> None:
    """Put the leaf on the clip player's clip window, on each shape of the bloom (and on top of it)."""
    try:
        shapes = api.layout_get({"bloom": bloom_id, "flat": True}).get("shapes") or {}
    except ApiError:
        return
    for shape, info in shapes.items():
        box = next((row["box"] for row in info.get("items") or []
                    if row.get("kind") == KIND and row.get("box")), None)
        if box is None:
            continue
        try:
            api.item_place({"item": source_id, "bloom": bloom_id, "shape": shape, "x": box["x"], "y": box["y"],
                            "scale": 1.0, "bounds": "fit", "bounds_width": max(1.0, box["width"]),
                            "bounds_height": max(1.0, box["height"]), "bounds_align": "center"})
        except ApiError as exc:
            log.info("clip player: couldn't fit the raider's clip: %s", exc.message)


def hide_raider_clip(api) -> None:
    from sprigcast.output import clip_page

    if not _raider:
        return
    shown = dict(_raider)
    _raider.clear()
    hold(False)
    globals()["NOW"] = {**NOW, "since": -1e9, "raid": False}
    try:
        for bloom_id in shown["blooms"]:
            api.item_hide({"item": shown["source"], "bloom": bloom_id})
        api.source_set({"source": shown["source"], "settings": {"url": "about:blank"}})
    except ApiError as exc:
        log.info("clip player: the raider's clip didn't hide: %s", exc.message)
    clip_page.stop()


class RaidWatch:
    """Reads your Twitch chat (no sign-in needed to read) while a clip player with Raider's clip on exists."""

    def __init__(self):
        self.reader = None
        self.login = ""

    def look(self, api) -> None:
        login = ""
        if any(s.kind == KIND and (s.settings or {}).get("raid_clips", True) for s in api.col.sources):
            try:
                from sprigcast.output import twitch_auth

                login = str(twitch_auth.remembered_login() or "")
            except Exception:  # noqa: BLE001
                login = ""
        if login and login != self.login:
            from sprigcast.chat import twitch

            twitch.unlisten(self.reader)  # (one shared link per channel: twitch.listen)
            self.reader = twitch.listen(login, lambda m: heard(_window_api(), m))
            self.login = login
        elif not login and self.login:
            from sprigcast.chat import twitch

            twitch.unlisten(self.reader)
            self.reader = None
            self.login = ""


WATCH = RaidWatch()


def look_now(api) -> None:
    if api is None:
        return
    WATCH.look(api)
    with _later_lock:
        jobs = list(_later)
        _later.clear()
    for job in jobs:
        try:
            job()
        except Exception:  # noqa: BLE001
            log.warning("clip player: a raid job failed", exc_info=True)
    if _raider and (time.monotonic() >= float(_raider.get("until", 0)) or output_since("stream") is None):
        hide_raider_clip(api)


def _window_api():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:  # noqa: BLE001
                return None
    return None


def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(lambda: look_now(_window_api()))
    timer.start()
    return timer


_TIMER = None
try:  # made now, on the window's thread (plugins load there)
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover
    log.debug("clip player: no raid timer", exc_info=True)


# (user 2026-12-05) Source.sample: the title card as a clip starts, for its Preview and its look in Build
def _title_sample(cls, settings: dict[str, Any]):
    return paint_fitted("That Was Close", "Clipped by a viewer", settings)


ClipTitleSource.sample = classmethod(_title_sample)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------

moments.add(ClipFrameSource, (("clip", "Clip Plays"), ("raid", "Raider's Clip")),
            lambda settings, moment, _gone, detail, _size: ClipPlayerSource.sample(dict(FRAME_FROM), detail,
                                                                                   f"twitch:{moment}"))
ClipFrameSource.simulations = classmethod(lambda _cls, _settings: [])  # listed once, on the player


def _title_moment(settings, moment, _gone, detail, _size):
    if moment == "long":
        return paint_fitted("Moplet's perfect no-hit run on the final boss", "Clipped by Kettlekit", settings, detail)
    return paint_fitted("That Was So Close", "Clipped by Hootlet", settings, detail)


moments.add(ClipTitleSource, (("clip", "Clip Starts"), ("long", "Long Clip Name")), _title_moment)
