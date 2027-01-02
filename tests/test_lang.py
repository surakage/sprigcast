"""Other languages (core/lang.py): the catalogs keep what the code fills in, and nothing is cut off on screen."""

import json
import os
import re
import subprocess
import sys
from importlib import resources
from pathlib import Path

import pytest

from sprigcast.core import lang

LANGS = [code for code in lang.LANGUAGES if code != lang.ENGLISH]
NAMES = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
TAGS = re.compile(r"</?[a-zA-Z]+")
# Words that are SprigCast's own names and stay English in every language (user, 2026-11-28).
BRAND = ("Build", "Live", "Overlay", "Repot")


def _catalog(code: str) -> dict[str, str]:
    text = resources.files("sprigcast.data").joinpath("lang", f"{code}.json").read_text(encoding="utf-8")
    return json.loads(text)


def test_english_is_the_text_as_written():
    assert lang.tr("Freeze for {seconds} s", seconds=5) == "Freeze for 5 s"
    assert lang.tr(None) is None and lang.tr(3) == 3


@pytest.mark.parametrize("code", LANGS)
def test_each_language_reads_and_fills_in_names(code):
    assert lang.catalog(code), f"{code}.json is missing or empty"
    lang.use(code)
    try:
        assert lang.tr("Settings") != "Settings"
        assert lang.tr("A name nobody translated: {name}", name="Moss") == "A name nobody translated: Moss"
    finally:
        lang.use(lang.ENGLISH)


@pytest.mark.parametrize("code", LANGS)
def test_translations_keep_names_tags_and_lines(code):
    wrong = []
    for english, there in _catalog(code).items():
        if not isinstance(there, str):
            wrong.append((english, "not text"))
            continue
        if sorted(set(NAMES.findall(english))) != sorted(set(NAMES.findall(there))):
            wrong.append((english, there))
        elif sorted(TAGS.findall(english)) != sorted(TAGS.findall(there)):
            wrong.append((english, there))
        elif english.count("\n") != there.count("\n"):
            wrong.append((english, there))
    assert not wrong, wrong[:10]


def test_french_says_vous():
    """SprigCast's French says "vous" on the PC and the phone; a "tu" line slips in when a PR writes its own French.
    "Ton" with a capital is the Tone filter."""
    words = re.compile(r"\b([Tt]u|[Tt]es|[Tt]oi|[Tt]a|ton)\b")
    for path in ("src/sprigcast/data/lang/fr.json", "companion/lang/fr.json"):
        lines = json.loads((Path(__file__).parents[1] / path).read_text(encoding="utf-8"))
        assert [line for line in lines.values() if words.search(line)] == [], path


@pytest.mark.parametrize("code", LANGS)
def test_own_names_stay_english(code):
    catalog = _catalog(code)
    assert all(catalog.get(word, word) == word for word in BRAND), [(w, catalog.get(w)) for w in BRAND]


# The too-long check: the window and every Settings page, at the smallest supported screen, in each language.
FIT = r'''
import os, sys, tempfile
from pathlib import Path
from PySide6.QtCore import QCoreApplication, QSettings, Qt
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QTabBar, QWidget

app = QApplication([])
QCoreApplication.setOrganizationName("SprigCastFitTest")
QCoreApplication.setApplicationName("Fit" + os.environ["SPRIGCAST_LANGUAGE"])
QSettings().clear()
import keyring
keyring.get_password = lambda *a: None
from sprigcast.app import main_window as mw
from sprigcast.app import theme
from sprigcast.app.live_stage import Elided
from sprigcast.app.main import load_collection

mw.modal = lambda w, *a, **k: w.show()
theme.apply_theme(app)  # its font and padding, as people see it
cut = set()


def check(root, where):
    for w in [root] + root.findChildren(QWidget):
        if not w.isVisible() or w.width() <= 0 or isinstance(w, Elided):
            continue
        icon_only = getattr(w, "toolButtonStyle", lambda: None)() == Qt.ToolButtonStyle.ToolButtonIconOnly
        if isinstance(w, QAbstractButton) and w.text() and not w.text().endswith(" …") and not icon_only:
            icon = w.iconSize().width() + 8 if not w.icon().isNull() else 0
            if w.fontMetrics().horizontalAdvance(w.text().replace("&", "")) + icon > w.width():
                cut.add(f"{where}: button {w.text()!r}")
        if (isinstance(w, QLabel) and w.text() and not w.wordWrap() and not w.text().startswith("<")
                and "<span" not in w.text() and "\n" not in w.text() and w.pixmap().isNull()):
            if w.fontMetrics().horizontalAdvance(w.text()) > w.width() + 2:
                cut.add(f"{where}: label {w.text()!r}")
        if isinstance(w, (QAbstractButton, QLabel, QComboBox, QLineEdit)) and (w.text() if hasattr(w, "text")
                                                                              else w.currentText()):
            seen = w.visibleRegion().boundingRect()  # a page wider than its window is clipped on the right
            if not seen.isEmpty() and seen.top() == 0 and seen.bottom() >= w.height() - 1 and seen.right() < w.width() - 3:
                cut.add(f"{where}: past the right edge {(w.text() if hasattr(w, 'text') else w.currentText())!r}")
        if isinstance(w, QTabBar):
            for i in range(w.count()):
                if w.fontMetrics().horizontalAdvance(w.tabText(i)) > w.tabRect(i).width() - 8:
                    cut.add(f"{where}: tab {w.tabText(i)!r}")


def settle(n=10):
    import time
    for _ in range(n * 4):  # pages finish building a few ticks after they show
        app.processEvents()
        time.sleep(0.01)


tmp = Path(tempfile.mkdtemp())
win = mw.MainWindow(load_collection(tmp / "scenes.json"), tmp / "scenes.json")
win.show()
win.resize(1024, 768)
settle(20)
for mode in ("build", "live"):
    win._set_mode(mode)
    settle()
    check(win, mode)
win._open_settings()
settle()
from sprigcast.app.settings_window import SettingsWindow
dlg = next(t for t in app.topLevelWidgets() if isinstance(t, SettingsWindow))
dlg.resize(984, 708)
for row in range(dlg.tabs.count()):
    dlg.tabs.setCurrentRow(row)
    settle(6)
    check(dlg, "settings " + dlg.tabs.item(row).text())
dlg.reject()
settle()
# V1: each place's own pop-up (the gear on Live), as wide as a 1024-wide screen lets it be.
from sprigcast.app import place_dialog as pd
from sprigcast.core.scene import Output
pd._room = lambda: 1000
win.collection.outputs += [Output(id=f"fit-{s}", type="stream", service=s, canvas="horizontal", key_ref=f"fit/{s}")
                           for s in ("twitch", "youtube", "kick")]
for service in ("twitch", "youtube", "kick"):
    place = pd.PlaceDialog(win.collection, f"fit-{service}", win)
    place.show()
    settle(6)
    check(place, "place " + service)
    place.reject()
print("\n".join(sorted(cut)))
sys.stdout.flush()
os._exit(0)
'''


@pytest.mark.parametrize("code", [lang.ENGLISH] + LANGS)
def test_no_text_is_cut_off_at_1024x768(code, tmp_path):
    env = dict(os.environ, SPRIGCAST_LANGUAGE=code, QT_QPA_PLATFORM="offscreen",
               QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox")
    src = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    run = subprocess.run([sys.executable, "-c", FIT], env=env, cwd=tmp_path, capture_output=True, text=True,
                         timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]
    cut = [line for line in run.stdout.splitlines() if line.strip()]
    assert not cut, "\n".join(cut)
