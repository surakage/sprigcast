"""Mac and Linux keep the same Qt translation files as Windows (prune.py QT_WORDS), read by qt_words.py."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_qt_words_prints_what_windows_keeps():
    out = subprocess.run([sys.executable, "-I", str(ROOT / "packaging" / "qt_words.py")],
                         capture_output=True, text=True, check=True).stdout.split()
    assert {"qtbase_es.qm", "qtbase_fr.qm"} <= set(out)  # the languages SprigCast speaks besides English
    line = next(l for l in (ROOT / "packaging" / "prune.py").read_text().splitlines() if l.startswith("QT_WORDS"))
    assert all(f'"{name}"' in line for name in out)


def test_build_unix_keeps_them():
    script = (ROOT / "packaging" / "build_unix.sh").read_text()
    assert "qt_words.py" in script
    assert 'rm -f "$qt"/Qt/translations/*.qm' not in script
