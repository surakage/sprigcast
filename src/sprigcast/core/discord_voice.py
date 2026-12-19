"""Who is talking on Discord (user 2026-12-16 guest PNGtubers, step 2): Discord's own StreamKit voice widget runs in
one small hidden page in SprigCast's page helper, and SprigCast only reads which people in the call are talking. No
bot joins the call, and Discord itself decides who talks, so people are never mixed up. Each person is known by their
Discord id (read from their avatar picture's address), or by name when they use a default avatar.

The page runs only while a PNGtuber follows someone on Discord (`level` is being asked), and closes on its own a few
seconds after the last one stops. Discord desktop must be open on this PC; the first time, Discord asks to allow
StreamKit (once).

    set_widget(url)      # the Voice Widget address from streamkit.discord.com/overlay (False: not one)
    people()             # [(key, name, talking)] in the call now, for the PNGtuber's Mic list
    level(key)           # 1.0 while that person talks, else 0.0 (starts the page when needed)
"""

from __future__ import annotations

import logging
import re
import threading
import time

log = logging.getLogger(__name__)

PAGE_ID = "discord-voice"  # its own page in the page helper, never a leaf
WIDGET = re.compile(r"^https://streamkit\.discord\.com/overlay/voice/(\d{5,25})/(\d{5,25})(?:[/?#].*)?$")
EVERY_S = 0.12  # how often who's talking is read (a talking picture changes within about a tenth of a second)
IDLE_S = 8.0  # the page closes this long after nothing asks
# Reads the widget's list: each person's avatar address (with their Discord id), name, and whether they talk.
READ_JS = r"""(() => {
  const out = [];
  for (const li of document.querySelectorAll('li')) {
    const img = li.querySelector('img');
    if (!img) continue;
    const m = /\/avatars\/(\d+)\//.exec(img.src || '');
    const name = ((li.querySelector('[class*="name"]') || {}).textContent || '').trim().slice(0, 64);
    if (!m && !name) continue;
    const talking = /speaking/i.test(img.className || '') || /speaking/i.test(li.className || '');
    out.push([m ? m[1] : 'name:' + name, name, talking]);
  }
  return out;
})()"""

_lock = threading.Lock()
_widget: str | None = None
_people: dict[str, tuple[str, bool]] = {}  # key -> (name, talking)
_asked = 0.0
_thread: threading.Thread | None = None


def parse_widget(url: str) -> tuple[str, str] | None:
    """(server id, channel id) from a StreamKit Voice Widget address, or None."""
    found = WIDGET.match(str(url or "").strip())
    return (found.group(1), found.group(2)) if found else None


def set_widget(url: str | None) -> bool:
    """Use this Voice Widget address ("" or None: Discord mode off). False when it isn't one."""
    global _widget
    url = str(url or "").strip()
    if url and parse_widget(url) is None:
        return False
    with _lock:
        changed = url != (_widget or "")
        _widget = url or None
        if changed:
            _people.clear()
    if changed:
        _close()
    return True


def widget() -> str | None:
    return _widget


def page_settings(url: str) -> dict:
    """The hidden page: small, silent, few pictures a second (nothing of it is ever shown)."""
    return {"url": url, "width": 320, "height": 240, "mute": True, "custom_fps": True, "fps": 1,
            "keep_running": True, "audio_to_mixer": False}


def read(value) -> dict[str, tuple[str, bool]]:
    """The page's answer as key -> (name, talking); anything malformed is skipped."""
    out: dict[str, tuple[str, bool]] = {}
    for row in value if isinstance(value, list) else []:
        if isinstance(row, (list, tuple)) and len(row) == 3 and isinstance(row[0], str) and row[0]:
            out[row[0][:80]] = (str(row[1] or "")[:64], bool(row[2]))
    return out


def people() -> list[tuple[str, str, bool]]:
    """Who is in the call now (as last read), A to Z. Asking starts the page for a while, so the list fills."""
    _want()
    with _lock:
        rows = [(key, name or key, talking) for key, (name, talking) in _people.items()]
    return sorted(rows, key=lambda r: r[1].casefold())


def level(key: str) -> float:
    """1.0 while this person talks on Discord, else 0.0."""
    _want()
    with _lock:
        found = _people.get(key)
    return 1.0 if found is not None and found[1] else 0.0


def _host():
    from sprigcast.sources import browser

    host = browser._host
    return host if host is not None and hasattr(host, "open") and hasattr(host, "eval") else None


def _want() -> None:
    """Something follows Discord: keep the page (start it if it isn't running)."""
    global _asked, _thread
    if _widget is None:
        return
    with _lock:
        _asked = time.monotonic()
        if _thread is not None and _thread.is_alive():
            return
        _thread = threading.Thread(target=_run, name="discord-voice", daemon=True)
        _thread.start()


def _run() -> None:
    url = _widget
    host = _host()
    if url is None or host is None:
        return
    host.open(PAGE_ID, page_settings(url))
    log.info("discord voice: listening for who talks")
    misses = 0
    try:
        while _widget == url and time.monotonic() - _asked < IDLE_S:
            ok, value = host.eval(PAGE_ID, READ_JS, timeout=1.0)
            if ok:
                found = read(value)
                with _lock:
                    _people.clear()
                    _people.update(found)
                misses = 0
            else:
                misses += 1
                if misses == 50:  # about a minute with no answer: say so once (Discord closed, not allowed yet)
                    log.info("discord voice: the voice widget isn't answering (is Discord open?)")
            time.sleep(EVERY_S)
    finally:
        with _lock:
            for key, (name, _talking) in list(_people.items()):
                _people[key] = (name, False)  # nobody stays "talking" once it stops reading
        _close()
        log.info("discord voice: stopped listening")


def _close() -> None:
    host = _host()
    if host is not None and hasattr(host, "close"):
        try:
            host.close(PAGE_ID)
        except Exception:  # noqa: BLE001 (the helper already gone)
            log.debug("discord voice: page close", exc_info=True)
