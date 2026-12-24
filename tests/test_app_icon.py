"""The app icon: the bare S on transparency, every .ico size drawn from the vector."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

pytest.importorskip("PySide6")
PIL = pytest.importorskip("PIL.Image")


@pytest.fixture(autouse=True)
def _a_widget_app():
    """make_icon makes a QGuiApplication when there is no app yet. Run first in its CI group, that left the tests after
    it an app that can't hold widgets ("Cannot create a QWidget without QApplication", an abort). A QApplication made
    first serves both."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_logo_has_no_tile():
    svg = (ROOT / "src" / "sprigcast" / "data" / "logo.svg").read_text()
    assert "<rect" not in svg


def test_ico_has_every_size_transparent_and_drawn_from_vector(tmp_path):
    import make_icon
    from PIL import Image, ImageChops

    out = tmp_path / "sprigcast.ico"
    make_icon.main(str(out))
    ico = Image.open(out)
    assert sorted(s for s, _ in ico.info["sizes"]) == list(make_icon.SIZES)
    for size in make_icon.SIZES:
        ico.size = (size, size)
        frame = ico.copy().convert("RGBA")
        assert frame.size == (size, size)
        for corner in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
            assert frame.getpixel(corner)[3] == 0, (size, corner)
        assert ImageChops.difference(frame, make_icon.render(size)).getbbox() is None, size


def test_icns_has_every_mac_size_drawn_from_vector(tmp_path):
    import make_icon
    from PIL import Image, ImageChops

    out = tmp_path / "SprigCast.icns"
    make_icon.main(str(out))
    from PIL.IcnsImagePlugin import IcnsFile

    assert Image.open(out).format == "ICNS"
    with open(out, "rb") as fp:
        icns = IcnsFile(fp)
        entries = {w * scale: (w, h, scale) for w, h, scale in icns.itersizes()}  # pixels -> (points, points, scale)
        for size in make_icon.MAC_SIZES:
            assert size in entries, (size, sorted(entries))
            frame = icns.getimage(entries[size]).convert("RGBA")
            assert frame.size == (size, size)
            assert frame.getpixel((0, 0))[3] == 0, size
            assert ImageChops.difference(frame, make_icon.render(size)).getbbox() is None, size


def test_mac_app_names_its_icon():
    plist = (ROOT / "packaging" / "unix" / "Info.plist").read_text()
    assert "<key>CFBundleIconFile</key><string>SprigCast</string>" in plist
    assert "SprigCast.icns" in (ROOT / "packaging" / "build_unix.sh").read_text()
