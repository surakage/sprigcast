"""Chat Walkers' and Critter Battles' chat lines, sent from a thread of their own, in order.

(Maple, 24/7 Mac build 14: a Battle Royale's frames ran late) community.say reads the signed-in Twitch account from the
system's password store first, and on the canvas's thread that held one frame 40-120 ms. Here a line is handed over at
once and goes out in the order it was said.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

INLINE = [False]  # (tests) send at once, on the caller's thread
_QUEUE: queue.SimpleQueue = queue.SimpleQueue()
_WORKER: list[threading.Thread] = []
_LOCK = threading.Lock()


def send(job: Callable, *args) -> None:
    """job(*args) (community.say, chat_bot.say) on the chat thread, after the lines before it."""
    if INLINE[0]:
        job(*args)
        return
    _QUEUE.put((job, args))
    with _LOCK:
        if not _WORKER:
            _WORKER.append(threading.Thread(target=_work, name="walker-chat", daemon=True))
            _WORKER[0].start()


def _work() -> None:
    while True:
        job, args = _QUEUE.get()
        try:
            job(*args)
        except Exception:  # noqa: BLE001 (a line that can't go out never stops the next one)
            log.info("chat walkers: a chat line didn't go out", exc_info=True)
