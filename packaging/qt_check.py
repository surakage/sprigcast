"""Can the built copy's web pages open? They run in SprigCastPages (CEF, native/pages): the program must be in the
build, and Qt WebEngine and Qt Quick must be gone (SprigCast doesn't use them; they'd only grow the download).

Usage: qt_check.py   (exits 1 with what failed)
"""
from __future__ import annotations

import importlib.util
import sys


def main() -> int:
    from sprigcast.app import cef_pages

    path = cef_pages.bundled()
    if path is None:
        print("SprigCastPages (CEF) isn't in the build: web pages can't open", file=sys.stderr)
        return 1
    left = [m for m in ("PySide6.QtWebEngineCore", "PySide6.QtQuick") if importlib.util.find_spec(m) is not None]
    print(f"web pages: CEF ({path})" + (f"; Qt parts still here: {left}" if left else ""))
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
