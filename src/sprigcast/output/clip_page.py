"""A tiny local web page that shows one Twitch clip with Twitch's own clip player, for a browser leaf.

Twitch hands a clip's video file only to its channel's owner, so another channel's clip (Break & End Guard's raid
clip) is shown with Twitch's embed player. That player only plays inside a page on a named site (its `parent`),
and refuses a bare IP or a file, so this serves the page at http://localhost:<port>/clip?id=<clip>. It runs only
while a clip is wanted (start() / stop()), on 127.0.0.1, answers only that one path, and holds no state but the
port.
"""

from __future__ import annotations

import html
import logging
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger(__name__)

CLIP_ID = re.compile(r"^[A-Za-z0-9_-]{1,120}$")
PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Clip</title><style>
html, body {{ margin: 0; height: 100%; background: transparent; overflow: hidden; }}
iframe {{ border: 0; width: 100%; height: 100%; display: block; }}
</style></head><body><iframe src="https://clips.twitch.tv/embed?clip={clip}&amp;parent=localhost&amp;autoplay=true&amp;muted=false"
allow="autoplay; fullscreen" allowfullscreen></iframe></body></html>"""

_lock = threading.Lock()
_server: ThreadingHTTPServer | None = None


class _Page(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        where = urllib.parse.urlsplit(self.path)
        clip = (urllib.parse.parse_qs(where.query).get("id") or [""])[0]
        if where.path != "/clip" or not CLIP_ID.match(clip):
            self.send_error(404)
            return
        body = PAGE.format(clip=html.escape(clip)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # quiet: no clip ids or addresses in the log
        pass


def start() -> int:
    """Serve the page (if it isn't already). Its port."""
    global _server
    with _lock:
        if _server is None:
            from sprigcast.core.local_http import LocalServer

            _server = LocalServer(("127.0.0.1", 0), _Page)
            _server.name = "clip page"
            _server.daemon_threads = True
            threading.Thread(target=_server.serve_forever, name="clip-page", daemon=True).start()
            log.info("clip page: serving on port %d", _server.server_address[1])
        return int(_server.server_address[1])


def url(clip_id: str) -> str:
    """The page's address for this clip (starts the page)."""
    return f"http://localhost:{start()}/clip?id={urllib.parse.quote(clip_id)}"


def stop() -> None:
    global _server
    with _lock:
        server, _server = _server, None
    if server is not None:
        server.shutdown()
        server.server_close()
        log.info("clip page: stopped")
