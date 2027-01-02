"""A web page as a source: alerts, chat overlays, goal bars, TikFinity widgets, any URL or local HTML file.

Pages are drawn by SprigCastPages (CEF, the newest Chromium) in its own process (app/browser_helper.py); this
class only asks for a page and picks up its newest frame. A page that nothing on screen shows is closed (its
Chromium process ends) unless "Keep running when hidden" is on, which keeps an alert box connected.

Settings: url, file (a local .html instead of a URL), width, height, fps (used when custom_fps is on,
else STANDARD_FPS), css, mute, audio_to_mixer (the page's sound goes to its own strip in SprigCast
instead of the desktop, app/page_sound.py), keep_running (off: the page sleeps while not on screen),
reload_on_air (reload the page each time a bloom showing it goes on air), never_rest (a page kept running is
not put to rest after ten minutes off screen: for one that must go on working unseen).
"""

from __future__ import annotations

import logging
import time
from typing import Any, Protocol

import numpy as np

from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

# Same idea as OBS's default, so overlays made for OBS look the same here.
DEFAULT_CSS = "body { background-color: rgba(0, 0, 0, 0); margin: 0px auto; overflow: hidden; }"

RELEASE_AFTER_S = 120  # a page kept running but hidden this long may be slow to draw its first picture back
STANDARD_FPS = 30  # smooth enough for alerts and widgets, and light

DEFAULTS: dict[str, Any] = {
    "url": "https://",
    "file": "",
    "width": 800,
    "height": 600,
    "custom_fps": False,
    "fps": STANDARD_FPS,
    "css": DEFAULT_CSS,
    "mute": False,
    "audio_to_mixer": True,
    "keep_running": False,
    "reload_on_air": False,
    "zoom": 1.0,
    "see_through": False,
    "hide_scrollbars": False,
    "outline_text": False,
}

# Style switches (user 2026-12-16): what OBS asks you to write CSS for, as switches (page_css adds them).
STYLE_CSS = {
    "see_through": "html, body { background: transparent !important; background-color: transparent !important; }",
    "hide_scrollbars": "::-webkit-scrollbar { display: none !important; }\n"
                       "html, body { overflow: hidden !important; scrollbar-width: none !important; }",
    "outline_text": "body, body * { text-shadow: -1px -1px 0 #000, 1px -1px 0 #000, -1px 1px 0 #000, "
                    "1px 1px 0 #000, 0 0 3px #000 !important; }",
}

# Page zoom choices (its settings card): smaller or bigger text and pictures in the same size of leaf.
ZOOMS = (0.5, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0)


def page_zoom(settings: dict[str, Any]) -> float:
    """The page's zoom, 1.0 for none (kept between 25% and 500%)."""
    try:
        zoom = float(settings.get("zoom", 1.0) or 1.0)
    except (TypeError, ValueError):
        return 1.0
    return min(5.0, max(0.25, zoom))


def page_css(settings: dict[str, Any]) -> str:
    """The CSS put in the page: its own Custom CSS, plus its zoom (CSS zoom, so two pages from the same site keep
    their own zoom, which Chromium's zoom levels, kept per site, would not)."""
    css = str(settings.get("css", "") or "")
    for key, rule in STYLE_CSS.items():
        if settings.get(key):
            css = f"{css}\n{rule}"
    zoom = page_zoom(settings)
    if zoom != 1.0:
        css = f"{css}\nhtml {{ zoom: {zoom:g} !important; }}"
    return css


def page_fps(settings: dict[str, Any]) -> int:
    """Frames per second the page is drawn at: its own rate when custom, else STANDARD_FPS.

    Older pages have no custom_fps: a rate other than the standard one counts as custom."""
    fps = int(settings.get("fps", STANDARD_FPS) or STANDARD_FPS)
    custom = settings.get("custom_fps", fps != STANDARD_FPS)
    return max(1, min(120, fps)) if custom else STANDARD_FPS


def sound_to_mixer(settings: dict[str, Any]) -> bool:
    """Whether the page's sound goes through SprigCast's mixer (the Sound card) instead of the desktop."""
    return bool(settings.get("audio_to_mixer", True)) and not settings.get("mute", False)


class Host(Protocol):
    """What the UI provides (app/browser_helper.RemoteHost). All methods may be called from any thread."""

    def open(self, source_id: str, settings: dict[str, Any]) -> None: ...

    def close(self, source_id: str) -> None: ...

    def pause(self, source_id: str, paused: bool) -> None: ...

    def take(self, source_id: str) -> np.ndarray | None: ...

    def read_audio(self, source_id: str, n: int) -> np.ndarray | None: ...

    def reload(self, source_id: str) -> None: ...


_host: Host | None = None


def set_host(host: Host | None) -> None:
    global _host
    _host = host


def use_card(luid: tuple[int, int] | None) -> None:
    """The native engine draws on this graphics card (its LUID; None: no engine): the browser helper draws pages
    on it too (Chromium's adapter: app/cef_pages.command). Any thread."""
    use = getattr(_host, "use_card", None)
    if use is not None:
        try:
            use(luid)
        except Exception:  # noqa: BLE001 - pages still work in memory
            log.warning("browser pages: couldn't move them onto the engine's card", exc_info=True)


def page_url(settings: dict[str, Any]) -> str:
    """The address to load: the local file when one is set, else the URL ("" when neither is usable)."""
    path = str(settings.get("file", "") or "").strip()
    if path:
        from pathlib import Path

        return Path(path).resolve().as_uri()
    url = str(settings.get("url", "") or "").strip()
    if url in ("", "https://", "http://"):
        return ""
    if "://" not in url and not url.startswith(("about:", "data:")):
        url = "https://" + url
    return url if is_link(url) else ""


NOT_A_LINK = "That isn't a link: check the page's address"


def is_link(url: str) -> bool:
    """Whether an address can be loaded: a web address with a real host (a dot in it, localhost, or an IP), a local
    file, or about:/data:. "https://not a link at all" isn't: the page helper tried it again every 3 s for ever and
    then said it had reloaded itself (Dew, 0.7 build 18 overnight, row C18)."""
    from urllib.parse import urlparse

    if url.startswith(("about:", "data:", "file:")):
        return True
    if any(c.isspace() for c in url):
        return False
    try:
        parts = urlparse(url)
        host = parts.hostname or ""
        parts.port  # noqa: B018 - a bad port ("host:abc") raises
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not host:
        return False
    return "." in host.strip(".") or host == "localhost" or ":" in host  # (":" for an IPv6 host)


def not_a_link(settings: dict[str, Any]) -> bool:
    """A link was typed, but it isn't one (so nothing loads)."""
    if str(settings.get("file", "") or "").strip():
        return False
    url = str(settings.get("url", "") or "").strip()
    return url not in ("", "https://", "http://") and not page_url(settings)


def page_name(settings: dict[str, Any]) -> str:
    """A short name for the list: 'streamelements.com/overlay/…' -> 'Streamelements', 'alerts.html' -> 'Alerts'."""
    from pathlib import Path
    from urllib.parse import urlparse

    url = page_url(settings)
    if url.startswith("file:"):
        word = Path(str(settings.get("file", ""))).stem
    else:
        host = urlparse(url).hostname or ""
        parts = [p for p in host.split(".") if p not in ("www", "dashboard", "widgets", "app")]
        word = parts[0] if parts else ""
    word = word.replace("_", " ").replace("-", " ").strip()
    return (word[:1].upper() + word[1:])[:24] if word else "Web Pages"  # (user 2026-12-09) was "Browser"


# Statuses that come from the page itself (they change back to "ok" on their own).
DESKTOP_SOUND = "Sound plays on desktop audio"
_PAGE_NOTES = (DESKTOP_SOUND, "Video can't play: page uses H.264 (MP4)",
               "Video can't play: format not supported", "Page helper keeps stopping")


def _opened(settings: dict[str, Any]) -> dict[str, Any]:
    """The settings a page opens with. A Phone leaf on a call from anywhere shows the guest link's host page
    (app/phone_away.py; its key is never in the saved settings)."""
    out = dict(settings)
    if out.get("phone") and out.get("away"):
        from sprigcast.app import phone_away

        out["url"] = phone_away.leaf_url(out)
    return out


def _phone_server():
    """The Phone leaves' server, if one runs (never started here)."""
    from sprigcast.app import phone_camera

    return phone_camera._server


@register("browser")
class BrowserSource(Source):
    label = "Browser"
    defaults = DEFAULTS
    sleeps = True
    stop_may_wait = False  # stop() only asks the window's thread to close the page: done in order, right here
    # (user 2026-12-15) the eye works as a bloom switch does: off, the page sleeps at once (closed, or paused when
    # kept running); on, it opens fresh. With the usual 5 s wait, an off and on in that time kept the old page.
    eye_off_sleeps_now = True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._open = False
        self._wanted = False  # started and awake: a page set later opens straight away
        self._blank = True  # send one clear frame so a new source has a size before the page draws
        self.first_picture = False  # the page has drawn since it (re)opened: a bloom switch waits for this
        self._phone_stream = None  # a Phone leaf whose phone streams to the engine itself (sources/phone_stream.py)

    @property
    def size(self) -> tuple[int, int]:
        return max(1, int(self.settings.get("width", 800))), max(1, int(self.settings.get("height", 600)))

    def _keep_running(self) -> bool:
        return bool(self.settings.get("keep_running", False))

    @property
    def slow_wake(self) -> bool:
        """Asleep, its page is closed: a bloom switch to it waits (at most 2 s) for the page's first paint, so
        an alert box never appears late. A page kept running is back at once."""
        if _host is None or not page_url(self.settings):
            return False
        return not (self._keep_running() and self._open) or self._device_let_go()

    def _device_let_go(self) -> bool:
        """Kept running but hidden RELEASE_AFTER_S or longer: Chromium may have let its drawing go, so its first
        picture back takes a moment and a switch waits for it too."""
        paused = getattr(self, "_paused_at", None)
        return paused is not None and time.monotonic() - paused >= RELEASE_AFTER_S

    def start(self) -> None:
        self._start_page()

    def _phone_direct(self):
        """A Phone leaf's phone stream read by the engine, once the phone sends one (the page then closes: no
        browser helper, no WebRTC). None for every other page, and for a phone still on the page."""
        code = self.settings.get("phone")
        if not code:
            return None
        from sprigcast.sources import phone_stream

        if not phone_stream.use_engine():
            return None
        port = phone_stream.port_for(str(code))
        stream = self._phone_stream
        if port is None or not phone_stream.live(str(code)):
            if stream is not None:  # the phone stopped streaming this way (or an older app took over): the page again
                stream.close()
                self._phone_stream = None
                if self._wanted:
                    self._start_page()
            return None
        if stream is None or stream.port != port:
            if stream is not None:
                stream.close()
            stream = self._phone_stream = phone_stream.PhoneStream(self.id, port)
            if _host is not None and self._open:
                _host.close(self.id)  # the phone streams to the engine now: the page goes
                self._open = False
            self.status = "ok"
            self.first_picture = True  # (the engine's player holds the picture; a switch needn't wait for a page)
        return stream

    def _start_page(self) -> None:
        self._wanted = True
        if self._phone_direct() is not None:
            return  # the engine reads the phone's own stream: no page
        if _host is None:
            self.status = "Web pages need SprigCast's page helper, which isn't installed"
            return
        if not page_url(self.settings):
            # Nothing to show: no Chromium page (each costs tens of MB). The preview draws a placeholder.
            if self._open:
                _host.close(self.id)
                self._open = False
            if not_a_link(self.settings):
                if self.status != NOT_A_LINK:
                    log.warning("browser source %s: its address isn't a link, so nothing loads", self.id)
                self.status = NOT_A_LINK
            else:
                self.status = "No page set"
            self._blank = True
            return
        self.status = "ok"
        if not self._open:
            self.first_picture = False
        _host.open(self.id, _opened(self.settings))
        self._open = True

    def stop(self) -> None:
        if _host is not None and self._open:
            _host.close(self.id)
        self._open = self._wanted = False
        if self._phone_stream is not None:
            self._phone_stream.close()
            self._phone_stream = None

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        if self._open or self._wanted:
            self._start_page()  # the host reloads only when something that matters changed
        elif self._keep_running() and page_url(self.settings):
            self._warm()  # Keep running switched on (Control API too): loaded now, not at the next start
        elif self.status in ("No page set", NOT_A_LINK) and page_url(self.settings):
            self.status = "ok"  # a page now, opened when something shows it (row 181 kept "No page set")

    def reload(self) -> None:
        """Load the page again (its bloom went on air with "Reload when on air")."""
        if _host is not None and self._open:
            _host.reload(self.id)

    def _warm(self) -> None:
        """A page kept running that nothing shows yet: loaded now and held paused, so its first switch on is at once.
        Kept-running pages were only loaded the first time their bloom came on: on the PC's first cold start the
        BRB pages weren't there 60 s in and both canvases were black for 4 s (build 44, 2026-12-05)."""
        if _host is None or self._open or not self._keep_running() or not page_url(self.settings):
            return
        if self._phone_direct() is not None:
            return  # the engine reads the phone's own stream: no page to keep warm
        self._start_page()
        self._wanted = False  # asleep: an update doesn't wake it
        _host.pause(self.id, True)
        self._paused_at = time.monotonic()

    def sleep(self) -> None:
        if not self._open or _host is None:
            self._wanted = False
            self._warm()
            return
        if self._keep_running():
            _host.pause(self.id, True)
            self._paused_at = time.monotonic()
        else:
            self.stop()

    def wake(self) -> None:
        self._blank = True
        if self._open and _host is not None:
            if self._device_let_go():
                self.first_picture = False  # back on a graphics device: a switch waits for its first picture
            self._paused_at = None
            _host.pause(self.id, False)
        else:
            self._start_page()

    # Sound: read by the mixer like a mic (read_block, gain); silent unless the page sends sound here.
    @property
    def gain(self) -> float:
        if self.settings.get("muted") or not sound_to_mixer(self.settings):
            return 0.0
        return float(10 ** (float(self.settings.get("volume_db", 0.0)) / 20))

    def read_block(self, n: int) -> np.ndarray:
        block = _host.read_audio(self.id, n) if _host is not None and self._open else None
        return block if block is not None else np.zeros((n, 2), dtype=np.float32)

    def page_sound(self):
        """What feeds the page's sound straight into the engine's mixer (app/page_sound.py feed), or None."""
        get = getattr(_host, "page_sound", None) if _host is not None and self._open else None
        return get(self.id) if get is not None and sound_to_mixer(self.settings) else None

    def native_sound(self):
        """A Phone leaf on its phone's own stream: the engine's player plays its sound into the mixer itself."""
        stream = self._phone_stream
        return stream.player if stream is not None and sound_to_mixer(self.settings) else None

    @property
    def engine_layout(self) -> tuple[int, int] | None:
        """A Phone leaf on its phone's own stream: the phone's picture drawn at the leaf's size."""
        return self.size if self._phone_stream is not None else None

    @property
    def engine_player(self):
        """The shared memory block the page's pictures are in, when the page runs in the browser helper: the
        native engine copies them onto the card from there itself (render/engine.py), and the render thread only
        calls :meth:`engine_tick`. A Phone leaf whose phone streams to the engine: the engine's own player."""
        stream = self._phone_direct()
        if stream is not None:
            return stream.player
        name = getattr(_host, "shared_name", None) if _host is not None and self._open else None
        return name(self.id) if name is not None else None

    def engine_tick(self) -> None:
        """Render thread, on a tick the engine took the page's picture itself: keep status and first paint."""
        stream = self._phone_stream
        if stream is not None:
            size = stream.size
            note = getattr(_phone_server(), "note_stream_size", None)
            if note is not None and size is not None and size != stream.said_size:
                stream.said_size = size
                note(str(self.settings.get("phone")), size)  # the leaf turns with the phone (phone_camera.turned)
            stream.hold_until_fits(size, self.size, bool(self.settings.get("follow", True)))
            return
        self._note_sound()
        if getattr(_host, "painted", lambda _id: False)(self.id):
            self._blank = False
            self.first_picture = True

    def _note_sound(self) -> None:
        """Status from what the page and its sound say: a video that can't play first, then desktop sound."""
        if _host is None or not (self.status == "ok" or self.status in _PAGE_NOTES or
                                 self.status.startswith("Reloaded itself")):
            return
        page = getattr(_host, "page_note", lambda _id: "")(self.id)
        sound = getattr(_host, "sound_note", lambda _id: "")(self.id)
        self.status = page or (DESKTOP_SOUND if sound else "ok")

    def video_frame(self) -> np.ndarray | None:
        self._note_sound()
        frame = _host.take(self.id) if _host is not None else None
        if frame is not None:
            self._blank = False
            self.first_picture = True
            return frame
        if self._blank:
            self._blank = False
            return np.zeros((2, 2, 4), dtype=np.uint8)  # see-through until the page has drawn
        return None
