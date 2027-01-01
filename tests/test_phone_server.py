

def test_a_connection_reset_mid_request_is_one_info_line(caplog):
    """The idle page helper closing its view page: an INFO line, not an ERROR with a traceback (build 6 PC)."""
    import logging

    from sprigcast.app import phone_server

    server = phone_server._Server.__new__(phone_server._Server)
    server.context = None
    with caplog.at_level(logging.INFO, logger="sprigcast.app.phone_server"):
        try:
            raise ConnectionResetError(10054, "reset")
        except ConnectionResetError:
            server.handle_error(None, ("127.0.0.1", 1))
        try:
            raise ValueError("a real mistake")
        except ValueError:
            server.handle_error(None, ("127.0.0.1", 1))
    levels = [(r.levelname, r.exc_info is not None) for r in caplog.records if r.name == "sprigcast.app.phone_server"]
    assert levels == [("INFO", False), ("ERROR", True)]
