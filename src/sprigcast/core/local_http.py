"""A small page server on 127.0.0.1 whose closed connections aren't tracebacks.

http.server's own handle_error prints a whole traceback for a page that went away mid-request ("ConnectionResetError:
[WinError 10054]" from socketserver.py and http/server.py when SprigCast closed, Dew's PC, 2026-12-12)."""

from __future__ import annotations

import logging
import sys
import threading
from http.server import ThreadingHTTPServer

log = logging.getLogger(__name__)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    name = "local page"

    def handle_error(self, request, client_address) -> None:  # never the address in the log
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, TimeoutError)):  # the other end went away
            log.debug("%s: a connection closed mid-request (%s)", self.name, type(exc).__name__)
            return
        log.exception("%s: a request failed", self.name)

    def stop_soon(self) -> None:
        """Stops serving on a thread of its own: shutdown() waits for serve_forever's next look (up to half a
        second), which held the window ~485 ms on a garden switch (Dew's PC, build 10)."""
        def stop() -> None:
            self.shutdown()
            self.server_close()

        threading.Thread(target=stop, name=f"{self.name} stop", daemon=True).start()
