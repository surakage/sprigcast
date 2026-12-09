"""A helper ends with code 0 even while its daemon thread still reads SprigCast's messages: Python's own shutdown
aborted there (code -6, "_enter_buffered_busy", Maple's Mac, 0.6 build 5)."""

import subprocess
import sys

SCRIPT = '''
import sys, threading
from sprigcast.app.browser_helper import leave
out = sys.stdout.buffer
lock = threading.Lock()
threading.Thread(target=lambda: [None for _ in sys.stdin.buffer], daemon=True).start()
out.write(b"said before leaving")
leave(out, lock)
'''


def test_a_helper_leaves_with_code_0_while_its_reader_waits():
    proc = subprocess.Popen([sys.executable, "-c", SCRIPT], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        out = proc.stdout.read()  # stdin stays open: the reader thread is still waiting when it leaves
        proc.wait(timeout=60)
    finally:
        proc.stdin.close()
    assert proc.returncode == 0
    assert out == b"said before leaving"
