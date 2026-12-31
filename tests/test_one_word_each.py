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
