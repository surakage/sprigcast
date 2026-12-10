"""U1 (upgrade list 2026-12-09): the windows that didn't fit a 1024x768 screen with a taskbar (the main window on
Build, Rewards, Chat Bot, Help SprigCast Grow) fit it now. The whole sweep, every window at five screens, runs in
its own workflow (size-check.yml); this keeps the ones that were cut from coming back between runs of it."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_windows_that_were_cut_fit_1024x768():
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox",
           "SIZECHECK_SETTLE": "1"}
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "sizecheck.py"), "1024x768",
                           "main-build", "rewards", "chat-bot", "report"],
                          env=env, capture_output=True, text=True, timeout=300)
    cut = [line for line in done.stdout.splitlines() if line.startswith("CUT")]
    assert done.returncode == 0 and not cut, "\n".join(cut) or done.stdout[-2000:] + done.stderr[-2000:]
