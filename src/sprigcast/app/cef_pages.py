"""Web page leaves drawn by CEF (native/pages, SprigCastPages) instead of Qt WebEngine.

The user chose (2026-12-15) to move web pages to CEF on the newest Chromium and then take Qt WebEngine out of the
download: Qt WebEngine's Chromium 140 stops YouTube at one minute on the PC (22 of 23 runs) where Chrome and OBS
(CEF) play on. SprigCastPages speaks the same pipe messages as app/browser_helper.py's Qt helper, so RemoteHost
drives either one; this module is the Python half: where the program is, how it is started, and what each page
is to be (page_spec), worked out here so the program itself holds no SprigCast rules.

For now it is only used when SPRIGCAST_PAGES_HELPER names the program (the build checks and Dew's PC trial).
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

HELPER_ENV = "SPRIGCAST_PAGES_HELPER"
MOST_FPS = 60  # CEF's own top rate for pages drawn off screen


def helper_path() -> Path | None:
    """SprigCastPages when it is there to use, else None (pages stay on Qt WebEngine)."""
    named = os.environ.get(HELPER_ENV, "").strip()
    if not named:
        return None
    path = Path(named)
    if path.is_file():
        return path
    log.warning("web pages: %s names %s, which isn't there; pages stay on Qt WebEngine", HELPER_ENV, named)
    return None


def cache_folder() -> str:
    """Where CEF keeps pages' cookies and storage: next to the Qt profile's, not in it (two engines can't share
    one), so a page signed in on Qt WebEngine signs in once more on CEF."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return str(Path(base) / "Slothbloom" / "SprigCast" / "pages")
    if sys.platform == "darwin":
        return str(Path.home() / "Library" / "Application Support" / "Slothbloom" / "SprigCast" / "pages")
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return str(Path(base) / "Slothbloom" / "SprigCast" / "pages")


def command(path: Path, card: tuple[int, int] | None = None) -> list[str]:
    """SprigCastPages' start line. Chromium flags SprigCast sets for every page ride along (the program adds the
    autoplay, page process and memory ones itself)."""
    args = [str(path), f"--sprigcast-cache={cache_folder()}"]
    from sprigcast.app import browser_host

    if browser_host._big_memory():
        args.append(f"--force-gpu-mem-available-mb={browser_host.GPU_MEM_MB}")
    if card is not None:
        low, high = card
        args.append(f"--use-adapter-luid={int(high)},{int(low) & 0xFFFFFFFF}")
    extra = os.environ.get("SPRIGCAST_PAGES_FLAGS", "").split()
    return args + extra


def _top_only(code: str) -> str:
    """A script for the page itself, not its frames (Chromium runs DevTools' new-document scripts in every frame)."""
    return "if (window.top === window) {\n" + code + "\n}"


def page_spec(settings: dict[str, Any]) -> dict[str, Any]:
    """What SprigCastPages makes of one browser source: address, size, rate, sound and the scripts each new
    document runs before its own (the OBS-style window.obsstudio, the video-can't-play watch, the source's CSS,
    refused-request notes). No sound script: Chromium hands SprigCastPages the page's sound itself."""
    from sprigcast.app import browser_host
    from sprigcast.app.page_requests import NET_JS
    from sprigcast.sources import browser

    scripts = [_top_only(browser_host.shim()), browser_host.MEDIA_JS]
    css = str(settings.get("css", "") or "")
    if css.strip():
        scripts.append(_top_only(browser_host.css_script(css)))
    scripts.append(_top_only(NET_JS))
    return {
        "url": browser.page_url(settings),
        "width": max(1, int(settings.get("width", 800))),
        "height": max(1, int(settings.get("height", 600))),
        "fps": max(1, min(MOST_FPS, browser.page_fps(settings))),
        "mute": bool(settings.get("mute", False)),
        "to_mixer": bool(settings.get("audio_to_mixer", True)),
        "scripts": scripts,
    }


def result_value(ok: bool, payload: bytes) -> tuple[bool, Any]:
    """(worked, value) from SprigCastPages' answer to an eval: DevTools' Runtime.evaluate result as JSON."""
    if not ok or not payload:
        return False, None
    try:
        answer = json.loads(payload)
    except ValueError:
        return False, None
    if answer.get("exceptionDetails"):
        return False, str(answer["exceptionDetails"].get("text", ""))
    return True, (answer.get("result") or {}).get("value")
