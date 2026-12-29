"""Pictures drawn with Qt on a Python thread that never empties a Cocoa pool, against one that does: what stays behind."""
import ctypes, sys, threading, time
sys.path.insert(0, "src")
from PySide6.QtGui import *; from PySide6.QtCore import *; from PySide6.QtWidgets import QApplication
app = QApplication([]); print(app.platformName())
from sprigcast.core import mac_memory as mm
sysl = ctypes.CDLL("/usr/lib/libSystem.B.dylib"); objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p; objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
def used():
    u = mm.MallocUse(); sysl.malloc_zone_statistics(None, ctypes.byref(u)); return u.size_in_use
def foot():
    try: return mm.footprint()
    except Exception: return 0
W = "Critter Bingo Pond Cast Canopy Quiz viewers type a letter 0123456789".split()
def canvas(w=900, h=300): i = QImage(w, h, QImage.Format_RGBA8888_Premultiplied); i.fill(0); return i
def text(size, say, scale=1.0, path=False, family="", px=True):
    def go(n):
        i = canvas(); p = QPainter(i); p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        f = QFont(family) if family else QFont(); s = size(n)
        f.setPixelSize(max(4, int(s))) if px else f.setPointSizeF(s)
        k = scale(n) if callable(scale) else scale
        p.scale(k, k); p.setFont(f); p.setPen(QColor("white"))
        if path:
            q = QPainterPath(); q.addText(20, 90, f, say(n)); p.drawPath(q)
        else: p.drawText(20, 90, say(n))
        p.end()
    return go
fix = lambda n: 40
word = lambda n: f"{W[n % len(W)]} {n}"
def metrics(n):
    f = QFont(); f.setPixelSize(20 + n % 60); QFontMetricsF(f).horizontalAdvance(word(n))
src = canvas(1280, 720)
def scaled(n): src.scaled(600 + n % 50, 400, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
def rounded(n):
    i = canvas(); p = QPainter(i); p.setRenderHint(QPainter.Antialiasing); g = QLinearGradient(0, 0, 0, 300); g.setColorAt(0, QColor("red")); g.setColorAt(1, QColor(n % 255, 2, 3)); p.setBrush(g); p.drawRoundedRect(10, 10, 500, 200, 20, 20); p.drawImage(QRectF(3, 3, 300, 200), src); p.end()
def pixmap(n): QPixmap.fromImage(src).toImage()
tests = {
 "text, one size": text(fix, word), "text, same words": text(fix, lambda n: "Hello there"),
 "text, 60 sizes": text(lambda n: 12 + n % 60, word), "text, sizes never seen": text(lambda n: 10 + n * .07, word, px=False),
 "text scaled 1.0 to 1.6 (new each)": text(fix, word, lambda n: 1 + (n % 997) / 1600), "text as a path": text(fix, word, path=True),
 "emoji, one size": text(fix, lambda n: "🌸🧠🎣⚔️🎡"[n % 5] + "🦥 " + word(n)), "emoji, 60 sizes": text(lambda n: 12 + n % 60, lambda n: "🌸🦥🎣🎲"),
 "emoji, scaled": text(fix, lambda n: "🌸🦥🎣🎲", lambda n: 1 + (n % 997) / 1600),
 "missing letters (日本 العربية)": text(fix, lambda n: f"日本語 العربية ไทย {n}"), "bold family": text(fix, word, family="Arial"),
 "font metrics": metrics, "smooth scaling": scaled, "box, gradient, picture": rounded, "pixmap": pixmap}
def run(name, call, times):
    out = {}
    def body(pool):
        for n in range(150): call(n)
        a, t = used(), time.time(); half = 0
        for n in range(150, 150 + times):
            p = objc.objc_autoreleasePoolPush() if pool else None
            call(n)
            if pool: objc.objc_autoreleasePoolPop(p)
            if n == 150 + times // 2: half = used()
        b = used(); out[pool] = f"{(b - a) / times / 1024:8.2f} KB a picture (2nd half {(b - half) / (times / 2) / 1024:8.2f}) {(b - a) / 1e6:7.1f} MB"
    for pool in (False, True):
        t = threading.Thread(target=body, args=(pool,)); t.start(); t.join()
    print(f"{name:36} no pool {out[False]} | pool {out[True]}", flush=True)
only = sys.argv[1:]
for name, call in tests.items(): run(name, call, 1500)
