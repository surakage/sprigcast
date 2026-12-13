"""Local page servers say a closed connection in one quiet line, not a traceback (Dew's PC, 2026-12-12)."""

import logging
import threading

from sprigcast.core.local_http import LocalServer


def test_a_page_that_went_away_is_no_traceback(caplog):
    caplog.set_level(logging.DEBUG, "sprigcast.core.local_http")
    server = LocalServer.__new__(LocalServer)
    server.name = "clip page"
    try:
        raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
    except ConnectionResetError:
        server.handle_error(None, ("127.0.0.1", 5000))
    assert "connection closed mid-request (ConnectionResetError)" in caplog.text
    assert "Traceback" not in caplog.text and "127.0.0.1" not in caplog.text


def test_stop_soon_leaves_the_caller_at_once():
    import time
    from http.server import BaseHTTPRequestHandler

    from sprigcast.core.local_http import LocalServer

    server = LocalServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    runner = threading.Thread(target=server.serve_forever, daemon=True)
    runner.start()
    started = time.perf_counter()
    server.stop_soon()
    assert time.perf_counter() - started < 0.1
    runner.join(2)
    assert not runner.is_alive()
