"""Who held everything up: the log's "everything waited" line says whether only Python waited or the whole of SprigCast
did, and which thread worked meanwhile (native/core/src/stall_look.cpp, core/pacing.py). Three switches to Main on the PC
waited 471 to 748 ms on build 17 (2026-12-31) and no line could name what held them."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap
import time

import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast.core import pacing

SCRIPT = textwrap.dedent("""
    import ctypes, logging, sys, threading, time
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
    from sprigcast.core import pacing

    def waits():  # PyDLL keeps Python's lock
        ctypes.PyDLL("kernel32").Sleep(900) if sys.platform == "win32" else ctypes.PyDLL(None).usleep(900_000)

    def works():
        time.sleep(0.2)  # (known by then, as the threads of a running SprigCast are)
        began = time.perf_counter()
        hold = sys.getswitchinterval()
        sys.setswitchinterval(5)  # nobody else gets the lock
        while time.perf_counter() - began < 0.9:
            pass
        sys.setswitchinterval(hold)
        time.sleep(0.5)  # (a thread that has ended can't be asked any more)

    pacing.watch_stalls()
    time.sleep(1.3)
    print("ready", flush=True)
    if sys.argv[1] != "nothing":
        t = threading.Thread(target={"waits": waits, "works": works}[sys.argv[1]], name="the-holder")
        t.start()
    time.sleep(2.0)
""")


def _start(what: str, **env):
    return subprocess.Popen([sys.executable, "-c", SCRIPT, what], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, **env})


def _line(process) -> str:
    out, _ = process.communicate(timeout=60)
    return next((line for line in out.splitlines() if line.startswith("everything waited")), "")


def test_the_thread_that_worked_is_named(player_lib):  # noqa: F811
    line = _line(_start("works"))
    found = re.search(r"only Python waited: in its last (\d+) ms the-holder used (\d+) ms of CPU", line)
    assert found, line
    assert int(found.group(2)) >= int(found.group(1)) / 3, line  # (a busy computer gives it less)


def test_a_holder_that_only_waited_is_said(player_lib):  # noqa: F811
    line = _line(_start("waits"))
    assert "only Python waited, and in its last" in line and "no Python thread worked" in line, line


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no signal that stops a program")
def test_all_of_sprigcast_kept_from_running_is_said(player_lib):  # noqa: F811
    import signal

    process = _start("nothing")
    while process.stdout.readline().strip() != "ready":
        pass
    process.send_signal(signal.SIGSTOP)
    time.sleep(0.8)
    process.send_signal(signal.SIGCONT)
    line = _line(process)
    assert "the whole of SprigCast was kept from running for" in line, line


def test_the_switch_turns_it_off(player_lib):  # noqa: F811
    line = _line(_start("waits", SPRIGCAST_NO_STALL_LOOK="1"))
    assert line and "only Python waited" not in line


def test_the_words():
    me = pacing.threading.get_ident()
    say = pacing.look_words
    assert say(700, [650, 0, -1, -1], []) == (
        "; the whole of SprigCast was kept from running for 650 ms of it, not only Python")
    assert "though all of SprigCast used 800 ms" in say(900, [0, 810, 800, 10], [(5, 0, "log-writer", None)])
    assert say(210, [0, 0, -1, -1], []) == "; only Python waited"
    text = say(700, [0, 580, 600, 500], [(500, 400, "MainThread", me), (20, 0, "log-writer", None)])
    assert text.startswith("; only Python waited: in its last 580 ms MainThread used 500 ms of CPU (400 in the system "
                           "itself), now at ") and "log-writer" not in text
