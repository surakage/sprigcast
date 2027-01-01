"""Real SprigCast from this checkout, offscreen, for test/live/live_pc_test.dart (the phone's link against a real PC).
Run by run_pc.sh. Writes /tmp/e2e/pc.json {port, code}; /tmp/e2e/cmd takes one word: code (a new pairing code) or
close (closes open pop-ups, which hold garden switches)."""
import json, os
from pathlib import Path
from PySide6.QtCore import QTimer, QCoreApplication
from PySide6.QtWidgets import QApplication
from sprigcast.app import main

OUT = Path("/tmp/e2e/pc.json"); CMD = Path("/tmp/e2e/cmd")

def look():
    app = QApplication.instance()
    if app is None:
        return QTimer.singleShot(500, look)
    for w in app.topLevelWidgets():
        server = getattr(w, "control", None)
        if server is not None and server.listening:
            def tick():
                if CMD.exists():
                    word = CMD.read_text().strip(); CMD.unlink()
                    if word == "close":
                        from PySide6.QtWidgets import QDialog
                        for d in QApplication.instance().topLevelWidgets():
                            if d.isVisible() and d.isWindow() and (isinstance(d, QDialog) or d.windowTitle() in ("Get Started",)):
                                print("E2E: closing", type(d).__name__, repr(d.windowTitle()), flush=True)
                                d.reject() if isinstance(d, QDialog) else d.close()
                        from sprigcast.app.gardens_menu import open_windows_holding_garden
                        print("E2E: still holding", open_windows_holding_garden(), flush=True)
                    if word in ("anywhere", "anywhere-off"):
                        links = getattr(server, "anywhere", None)
                        for d in links._devices():
                            links.set_on(d.id, word == "anywhere")
                            print("E2E: anywhere", word, d.name, flush=True)
                    if word == "code":
                        OUT.write_text(json.dumps({"port": server.port, "code": server.pairing.start(), "pid": os.getpid()}))
                QTimer.singleShot(300, tick)
            OUT.write_text(json.dumps({"port": server.port, "code": server.pairing.start(), "pid": os.getpid()}))
            print("E2E: API up on", server.port, flush=True)
            return tick()
    QTimer.singleShot(500, look)

orig = QApplication.__init__
def hooked(self, *a, **k):
    orig(self, *a, **k)
    QTimer.singleShot(1000, look)
QApplication.__init__ = hooked
main.run()
