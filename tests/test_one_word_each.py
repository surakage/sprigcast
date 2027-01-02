"""(Petal, build 16) one word for each thing: Horizontal and Vertical (not Landscape and Portrait), Sign In (not
Connect Account), and Build (SprigCast has no "Sources" to edit things in). A phone's own orientation keeps its
words (phone_camera)."""

import pathlib
import re

APP = pathlib.Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "app"
SAID = re.compile(r"""\b(?:tr|tt)\(\s*["']([^"']*)["']""")


def test_one_word_each_on_screen():
    found = []
    for path in APP.glob("*.py"):
        if path.name == "phone_camera.py":
            continue
        for words in SAID.findall(path.read_text(encoding="utf-8")):
            if re.search(r"\b(Landscape|Portrait)\b", words) or words == "Connect Account" or "in Sources" in words:
                found.append(f"{path.name}: {words}")
    assert not found, found


def test_every_window_title_has_a_line_icon():
    """(Petal, build 16) Sound, Voices, Plugins, Brand Kit, Optimize and Garden Check had coloured tiles, Chat a line
    icon: every title draws the pack's line icon now, and none falls back to the blank stand-in."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.rail_window import title_icon

    def inked(icon) -> int:
        image = title_icon(icon).toImage()
        return sum(1 for x in range(image.width()) for y in range(image.height()) if image.pixelColor(x, y).alpha())

    blank = inked("no-such-icon")
    names = set()
    for path in APP.glob("*.py"):
        names.update(re.findall(r'^    ICON = "([^"]+)"', path.read_text(encoding="utf-8"), re.M))
        names.update(re.findall(r'^    ICON = \("([^"]+)"', path.read_text(encoding="utf-8"), re.M))
    names.update({"health", "bolt"})
    assert len(names) >= 8
    assert [n for n in names if inked(n) == blank] == []
