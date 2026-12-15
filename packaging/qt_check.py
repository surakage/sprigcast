"""Do the built copy's web pages open? Both kinds SprigCast makes: a widget page (app/browser_host.py) and a Qt
Quick page (app/browser_quick.py, its QML imports). For the Mac download after prune_mac.py, which leaves out
every Qt part SprigCast doesn't use: a part it does use that went missing fails here, not on a streamer's Mac.

Usage: qt_check.py   (exits 1 with what failed)
"""
from __future__ import annotations

import os
import sys

QML = b"""
import QtQuick
import QtWebEngine
import QtWebChannel
Item { WebEngineView { id: view } WebChannel { id: channel } }
"""


def cef_check() -> int | None:
    """Pages on CEF (SprigCastPages in the build): Qt WebEngine is meant to be gone, so only the program is looked
    for. None when this build's pages still run on Qt WebEngine."""
    from sprigcast.app import cef_pages

    path = cef_pages.bundled()
    if path is None:
        return None
    import importlib.util

    left = [m for m in ("PySide6.QtWebEngineCore", "PySide6.QtQuick") if importlib.util.find_spec(m) is not None]
    print(f"web pages: CEF ({path})" + (f"; Qt parts still here: {left}" if left else ""))
    return 1 if left else 0


def main() -> int:
    on_cef = cef_check()
    if on_cef is not None:
        return on_cef
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtWebEngineQuick import QtWebEngineQuick
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    QtWebEngineQuick.initialize()
    app = QApplication([sys.argv[0]])
    failed = []

    engine = QQmlEngine()
    component = QQmlComponent(engine)
    component.setData(QML, QUrl("qrc:/check.qml"))
    if not component.isReady():
        failed.append("Qt Quick page: " + "; ".join(e.toString() for e in component.errors()))

    view = QWebEngineView()
    seen: list[bool] = []
    view.loadFinished.connect(lambda ok: (seen.append(ok), app.quit()))
    QTimer.singleShot(60000, app.quit)
    view.setHtml("<title>ok</title><p>SprigCast</p>")
    app.exec()
    if not (seen and seen[-1]):
        failed.append(f"widget page didn't load ({seen or 'no answer in 60 s'})")
    print("web pages: " + ("; ".join(failed) if failed else "both kinds open"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
