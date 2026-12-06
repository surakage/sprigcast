"""The Mac disk image: its window art and dmgbuild's icon spots agree, and the art draws at both sizes."""

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))


def _settings():
    tree = ast.parse((ROOT / "packaging" / "unix" / "dmg_settings.py").read_text())
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return values


def test_icon_spots_match_the_art():
    import make_dmg_background as art

    settings = _settings()
    assert settings["window_rect"][1] == (art.WIDTH, art.HEIGHT)
    assert settings["icon_size"] == art.ICON_SIZE
    spots = [node for node in ast.walk(ast.parse((ROOT / "packaging" / "unix" / "dmg_settings.py").read_text()))
             if isinstance(node, ast.Tuple) and len(node.elts) == 2
             and all(isinstance(e, ast.Constant) and isinstance(e.value, int) for e in node.elts)]
    pairs = {tuple(e.value for e in t.elts) for t in spots}
    assert art.APP in pairs and art.APPLICATIONS in pairs


def test_label_plate_reads_in_light_and_dark_mode():
    import make_dmg_background as art

    def luminance(hex_colour):
        rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

    plate = luminance(art.LABEL_PLATE)
    assert (1.05 / (plate + 0.05)) >= 4.5  # Finder's white names in dark mode
    assert ((plate + 0.05) / 0.05) >= 4.5  # its black names in light mode


def test_art_draws_at_both_sizes(tmp_path):
    pytest.importorskip("PySide6")
    import make_dmg_background as art
    from PySide6.QtWidgets import QApplication

    # A whole QApplication, which the script uses: its own QGuiApplication would outlive this test, and a later
    # test in the same run that makes a window would stop the run (Qt aborts on a widget without a QApplication).
    QApplication.instance() or QApplication([])

    art.main(str(tmp_path))
    from PIL import Image

    assert Image.open(tmp_path / "background.png").size == (art.WIDTH, art.HEIGHT)
    assert Image.open(tmp_path / "background@2x.png").size == (art.WIDTH * 2, art.HEIGHT * 2)
