"""Draw the installer's brand art as BMPs, at each size Inno Setup picks from for the screen's scaling.

back-*.bmp: the background behind every page (WizardBackImageFile, Inno Setup 6.7): Night Canopy, dark at the top and
    a low green canopy glow at the bottom, as the installer the user liked (2026-11-30) has its own colours.
side-*.bmp: the tall picture on the Welcome and Finish pages (the mascot on the same background).
top-*.bmp: the small square at the top right of every other page (the app icon on the header colour).

The background changes only from top to bottom, so the side picture, drawn on the same rows, meets it with no seam.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASCOT = ROOT / "brand" / "art" / "sloth-installer.png"  # the sloth hugging a vine
ICON = ROOT / "src" / "sprigcast" / "data" / "logo.svg"
MARK = ROOT / "brand" / "sprigcast-s-white-pink.svg"

# Night Canopy (app/theme.py). PAGE must match WizardBackColor in sprigcast.iss: the art's edges fade
# into it so the picture and the page read as one surface.
PAGE = "#0e1311"
HEADER = PAGE
DEEP = "#0b0f0d"
CANOPY = "#1d3428"
TEXT = "#f2f7f3"
MUTED = "#8b9a92"
ACCENT = "#4fd88f"

GLOW = "#1f3a2c"  # the canopy glow at the bottom of the background

# The sizes Inno Setup 6 lists for 100% to 250% scaling.
SIDE_SIZES = [(164, 314), (192, 386), (246, 459), (273, 556), (328, 604), (355, 700), (410, 797)]
TOP_SIZES = [(55, 55), (64, 68), (83, 80), (92, 97), (110, 106), (119, 123), (138, 140)]
# The whole wizard window (the modern style at 100% to 250%), background only, so a stretch doesn't show.
BACK_SIZES = [(620, 440), (775, 550), (930, 660), (1085, 770), (1240, 880), (1550, 1100)]
SIDE_SHARE = 0.87  # how much of the window's height the side picture covers (above the buttons), from its top


def _paint_back(p, w: int, h: int) -> None:
    """The page background: Night Canopy at the top, warming to a green canopy glow at the bottom. Top to bottom
    only, the same on every row, so pictures drawn on it at the same height meet it with no seam."""
    from PySide6.QtGui import QColor, QLinearGradient

    fall = QLinearGradient(0, 0, 0, h)
    fall.setColorAt(0.0, QColor(PAGE))
    fall.setColorAt(0.45, QColor(PAGE))
    fall.setColorAt(0.8, QColor("#14231b"))
    fall.setColorAt(1.0, QColor(GLOW))
    p.fillRect(0, 0, w, h, fall)


def _back(w: int, h: int):
    from PySide6.QtGui import QImage, QPainter

    image = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(image)
    _paint_back(p, w, h)
    p.end()
    return image


def _side(w: int, h: int):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QRadialGradient
    from PySide6.QtSvg import QSvgRenderer

    image = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    _paint_back(p, w, round(h / SIDE_SHARE))  # the page's own background, row for row
    # A soft glow behind the mascot.
    glow = QRadialGradient(QPointF(w / 2, h * 0.70), w * 0.62)
    glow.setColorAt(0.0, QColor(79, 216, 143, 46))
    glow.setColorAt(1.0, QColor(79, 216, 143, 0))
    p.fillRect(0, 0, w, h, glow)

    s = w / 164  # 1 at 100% scaling
    mark = w * 0.30
    QSvgRenderer(str(MARK)).render(p, QRectF((w - mark) / 2, 30 * s, mark, mark))
    font = QFont("Segoe UI Semibold")
    font.setPixelSize(round(19 * s))
    p.setFont(font)
    p.setPen(QColor(TEXT))
    top = 30 * s + mark + 8 * s
    p.drawText(QRectF(0, top, w, 28 * s), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, "SprigCast")
    small = QFont("Segoe UI")
    small.setPixelSize(round(10 * s))
    p.setFont(small)
    p.setPen(QColor(MUTED))
    p.drawText(QRectF(0, top + 26 * s, w, 18 * s), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, "Open-source streaming")

    # The mascot hugging its vine, standing on the bottom edge so the vine runs off the page.
    picture = QImage(str(MASCOT)).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    fade = QPainter(picture)  # the vine fades in at the top instead of starting in mid-air
    fade.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    ramp = QLinearGradient(0, 0, 0, picture.height() * 0.2)
    ramp.setColorAt(0.0, QColor(0, 0, 0, 0))
    ramp.setColorAt(1.0, QColor(0, 0, 0, 255))
    fade.fillRect(0, 0, picture.width(), round(picture.height() * 0.2), ramp)
    fade.end()
    room = h - (top + 50 * s)  # below the name and line
    sh = min(room, w * 0.9 * picture.height() / max(1, picture.width()))
    sw = sh * picture.width() / max(1, picture.height())
    # Shrink with Qt's area-averaging scaler first: drawing a 1024 px picture straight into ~180 px
    # skips pixels and leaves light specks in the fur.
    small = picture.scaled(round(sw), round(sh), Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    p.drawImage(QPointF((w - small.width()) / 2, h - small.height()), small)
    p.end()
    # Melt the right edge into the background: no seam where the picture meets the text.
    plain = _back(w, round(h / SIDE_SHARE)).copy(0, 0, w, h).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    ramp = QPainter(plain)
    ramp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    edge = QLinearGradient(w * 0.82, 0, w, 0)
    edge.setColorAt(0.0, QColor(0, 0, 0, 0))
    edge.setColorAt(1.0, QColor(0, 0, 0, 255))
    ramp.fillRect(0, 0, round(w * 0.82), h, QColor(0, 0, 0, 0))
    ramp.fillRect(QRectF(w * 0.82, 0, w * 0.18 + 1, h), edge)
    ramp.end()
    p = QPainter(image)
    p.drawImage(0, 0, plain)
    p.end()
    return image


def _top(w: int, h: int):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor(HEADER))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(w, h) * 0.86
    QSvgRenderer(str(ICON)).render(p, QRectF((w - side) / 2, (h - side) / 2, side, side))
    p.end()
    return image


def _save_bmp(image, path: Path) -> None:
    from PIL import Image
    from PySide6.QtGui import QImage

    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    data = bytes(rgb.constBits())[: rgb.sizeInBytes()]
    Image.frombuffer("RGB", (rgb.width(), rgb.height()), data, "raw", "RGB", rgb.bytesPerLine(), 1).save(path, "BMP")


def main(out: str) -> None:
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 - Qt needs one for painting
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    for w, h in SIDE_SIZES:
        _save_bmp(_side(w, h), folder / f"side-{w}x{h}.bmp")
    for w, h in BACK_SIZES:
        _save_bmp(_back(w, h), folder / f"back-{w}x{h}.bmp")
    for w, h in TOP_SIZES:
        _save_bmp(_top(w, h), folder / f"top-{w}x{h}.bmp")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "wizard")
