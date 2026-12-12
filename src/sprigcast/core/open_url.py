"""Open a web page in the default browser without holding the window.

On a Mac, QDesktopServices.openUrl waits for Launch Services to hand the link over: "Connect Twitch" froze the
window 1.6 s (Maple, Mac build 9). There it runs `open`, and on Linux `xdg-open`, as a separate program; Windows
keeps Qt's call on the UI thread, since ShellExecute wants a thread set up for COM."""

from __future__ import annotations

import logging
import subprocess
import sys

log = logging.getLogger(__name__)


def open_url(url: str) -> bool:
    """Ask the default browser to open `url`; True when it was asked."""
    if sys.platform == "darwin" or sys.platform.startswith("linux"):
        tool = "/usr/bin/open" if sys.platform == "darwin" else "xdg-open"
        try:
            subprocess.Popen([tool, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return True
        except OSError as exc:
            log.info("opening a link with %s failed (%s); asking Qt", tool, type(exc).__name__)
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    return QDesktopServices.openUrl(QUrl.fromEncoded(url.encode()))
