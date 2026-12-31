"""Previews never reach a real chat (user's channel got a sample drawing's line from Doodle Patch, Dew 2026-12-31).

play() runs a source's simulate(); while it runs, and on every worker it starts, on() is True and nothing is said in
chat (community.say, chat_bot.say). A plugin that says something later, when a made-up row's turn comes, marks the
row with on() as it goes in line and leaves chat alone for it; tests/test_previews_quiet.py plays every plugin's.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Callable

_ON: ContextVar[bool] = ContextVar("sprigcast_preview", default=False)


def on() -> bool:
    """A Preview is being played on this thread now: what's made here is made up."""
    return _ON.get()


@contextmanager
def quiet():
    token = _ON.set(True)
    try:
        yield
    finally:
        _ON.reset(token)


def play(source, simulation: str) -> bool:
    """source.simulate(simulation), with chat closed."""
    with quiet():
        return bool(source.simulate(simulation))


def carry(job: Callable) -> Callable:
    """The job for a worker: still a Preview's when a Preview started it."""
    if not on():
        return job

    @wraps(job)
    def made_up(*args):
        with quiet():
            return job(*args)

    return made_up
