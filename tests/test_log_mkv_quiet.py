import logging

from sprigcast.app.logbook import MkvElementQuiet


def _record(msg: str) -> logging.LogRecord:
    return logging.LogRecord("libav.matroska,webm", logging.ERROR, "", 0, msg, None, None)


def test_a_looping_webms_unknown_sized_element_is_information_said_now_and_then():
    """Zoosie (build 15): an ERROR every 20 s all stream from a looping clip that plays fine."""
    now = [0.0]
    quiet = MkvElementQuiet(clock=lambda: now[0])
    first = _record("Unknown-sized element at 0xfa46e inside parent with finite size")
    assert quiet.filter(first) and first.levelno == logging.INFO and "plays on" in first.msg
    for _ in range(29):
        now[0] += 20
        assert not quiet.filter(_record("Unknown-sized element at 0xfa46e inside parent with finite size"))
    now[0] += 20
    again = _record("Unknown-sized element at 0xfa46e inside parent with finite size")
    assert quiet.filter(again) and "29 times" in again.msg
    other = _record("EBML header parsing failed")
    assert quiet.filter(other) and other.levelno == logging.ERROR
