"""Web pages drawn by CEF (native/pages, SprigCastPages) on the newest Chromium.

The user chose (2026-12-15) to move web pages to CEF and take Qt WebEngine out of SprigCast: Qt WebEngine's
Chromium 140 stopped YouTube at one minute on the PC (22 of 23 runs) where Chrome and OBS (CEF) play on.
app/browser_helper.RemoteHost drives the program; this module is the Python half: where the program is, how it is
started, and what each page is to be (page_spec), worked out here so the program itself holds no SprigCast rules.

The download carries it on Windows, Mac and Linux; SPRIGCAST_PAGES_HELPER names another copy (checks, or a copy
built by hand when running from the source).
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
PANEL_FPS = 30  # a web panel (chat, activity feed) is read, not streamed


EXE = "SprigCastPages.exe" if sys.platform == "win32" else "SprigCastPages"


def bundled() -> Path | None:
    """SprigCastPages as the download carries it (sprigcast/engine/pages, packaging/build_*)."""
    pages = Path(__file__).resolve().parents[1] / "engine" / "pages"
    path = pages / "SprigCastPages.app" / "Contents" / "MacOS" / EXE if sys.platform == "darwin" else pages / EXE
    return path if path.is_file() else None


def helper_path() -> Path | None:
    """SprigCastPages when it is there to use, else None (web pages can't open, and say so).
    SPRIGCAST_PAGES_HELPER names another copy (the checks, or one built by hand)."""
    named = os.environ.get(HELPER_ENV, "").strip()
    if not named:
        return bundled()
    path = Path(named)
    if path.is_file():
        return path
    log.warning("web pages: %s names %s, which isn't there", HELPER_ENV, named)
    return bundled()
    if not named:
        return bundled()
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


def keep_log(as_name: str) -> None:
    """Chromium's log (errors only) starts empty at every helper start: the last one is kept as `as_name` beside it
    (Dew, build 19: the page errors of a stream were gone after the restart of an update)."""
    log_file = Path(cache_folder()) / "chromium.log"
    try:
        if log_file.is_file() and log_file.stat().st_size:
            os.replace(log_file, log_file.with_name(as_name))
    except OSError:
        pass  # in use or gone: the new run's log starts as before


QT_FOLDERS = ("web-sources", "web-sources-cache")  # Qt WebEngine's page data, unused since CEF (PR 1900)


def forget_qt_pages(base: str | None = None) -> None:
    """Qt WebEngine's page cookies and cache from before CEF, which nothing reads now (CEF keeps its own in
    cache_folder()): taken away once, so they stop taking room (Dew, build 19: 131 MB on the PC)."""
    if base is None:
        try:
            from PySide6.QtCore import QStandardPaths

            base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        except Exception:  # noqa: BLE001
            return
    if not base:
        return
    import shutil

    for name in QT_FOLDERS:
        folder = Path(base) / name
        if not folder.is_dir() or Path(cache_folder()).resolve() == folder.resolve():
            continue
        size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            logging.getLogger(__name__).info("pages: took away Qt WebEngine's old %s (%.0f MB), unused since CEF",
                                             name, size / 1e6)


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
    if sys.platform.startswith("linux"):
        # Chromium keeps its cookie key in the desktop keyring; on a desktop that logs in by itself (no keyring
        # unlocked) GNOME then asks "Choose password for new keyring" at the first page, and pages stay blank
        # until it's answered. SprigCast's own keys live elsewhere (core/password_store.py), so pages keep theirs
        # in the cache folder instead and nothing is asked.
        args.append("--password-store=basic")
    extra = os.environ.get("SPRIGCAST_PAGES_FLAGS", "").split()
    return args + extra


# Pages that fix themselves (user 2026-12-16): a page whose internet went for OFFLINE_S or more is loaded again once
# it's back (an alert box's connection often doesn't come back by itself). Chromium tells pages through the
# online/offline events; SprigCastPages reloads on this console line. Nothing runs while the internet is fine.
OFFLINE_S = 5
ONLINE_JS = """
(() => {
  if (window.__sprigcastOnline) return;
  window.__sprigcastOnline = true;
  let gone = navigator.onLine ? 0 : Date.now();
  addEventListener("offline", () => { gone = Date.now(); });
  addEventListener("online", () => {
    if (gone && Date.now() - gone >= %d) console.log("sprigcast:online-again");
    gone = 0;
  });
})();
""" % (OFFLINE_S * 1000)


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

    if settings.get("panel"):  # a web panel (app/custom_docks.py): a plain browser page, its sound on the desktop
        return {"url": browser.page_url(settings), "width": max(1, int(settings.get("width", 400))),
                "height": max(1, int(settings.get("height", 600))), "fps": PANEL_FPS,
                "scale": float(settings.get("scale", 1.0) or 1.0), "mute": False, "to_mixer": False,
                "popups_here": True, "scripts": []}
    scripts = [_top_only(browser_host.shim()), browser_host.MEDIA_JS]
    css = browser.page_css(settings)
    if css.strip():
        scripts.append(_top_only(browser_host.css_script(css)))
    scripts.append(_top_only(NET_JS))
    scripts.append(_top_only(ONLINE_JS))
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
