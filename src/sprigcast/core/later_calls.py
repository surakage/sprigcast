"""QTimer.singleShot(0, owner, call) that lets go of `call` when its owner goes first.

PySide (6.12) keeps such a call for good when the owner is deleted before the next turn of the event loop, and with
it everything the call holds: a page that asked for one more layout as Settings closed kept the whole page, about 1 MB
each time (found by tests/test_memory_each_window.py on GitHub's slower machine, 2027-01-02). SprigCast asks for some
240 of these. Here Qt is only given a number, and the call waits in a list of our own: taken out when it runs, or by
let_go() (ui_beat, ten times a second) once its owner is gone. When and where it runs is unchanged.

SPRIGCAST_OLD_LATER_CALLS=1 leaves PySide's own.
"""

from __future__ import annotations

import itertools
import logging
import os

log = logging.getLogger(__name__)

_waiting: dict[int, tuple] = {}  # number -> (the call, its owner)
_numbers = itertools.count(1)
_let_go = [0, 1]  # calls let go of so far; said at this many, then at twice as many


def install() -> None:
    """Once, before any window is made."""
    from PySide6.QtCore import QObject, QTimer

    real = QTimer.singleShot
    if getattr(real, "_lets_go", False) or os.environ.get("SPRIGCAST_OLD_LATER_CALLS") == "1":
        return

    def single_shot(*args, **kwargs):
        if kwargs or len(args) != 3 or args[0] != 0 or not isinstance(args[1], QObject) or not callable(args[2]):
            return real(*args, **kwargs)
        number = next(_numbers)
        _waiting[number] = (args[2], args[1])

        def run() -> None:
            waiting = _waiting.pop(number, None)
            if waiting is not None:
                waiting[0]()
        return real(0, args[1], run)

    single_shot._lets_go = True
    QTimer.singleShot = staticmethod(single_shot)


def let_go() -> int:
    """Drop the calls whose owner is gone (they can't run any more). On the window's thread. Returns how many."""
    if not _waiting:
        return 0
    import shiboken6

    gone = [number for number, (_call, owner) in list(_waiting.items()) if not shiboken6.isValid(owner)]
    for number in gone:
        _waiting.pop(number, None)
    if gone:
        _let_go[0] += len(gone)
        if _let_go[0] >= _let_go[1]:
            _let_go[1] = 2 * _let_go[0]
            log.info("later calls: %d let go so far, their window closed before they ran", _let_go[0])
    return len(gone)
