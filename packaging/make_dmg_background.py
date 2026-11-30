"""Draw the Mac disk image's window: Night Canopy, "Drag SprigCast into Applications", an arrow from the app to
the Applications folder, and the sloth on its vine below the arrow.

    make_dmg_background.py <folder>    writes background.png (640x400) and background@2x.png (1280x800)

The icons themselves are Finder's (packaging/unix/dmg_settings.py puts them at APP and APPLICATIONS). Finder
writes each icon's name in black in light mode and in white in dark mode, so the name sits on a mid-green
plate (LABEL_PLATE) that both colours read on (about 4.5:1 either way).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASCOT = ROOT / "brand" / "art" / "sloth-installer.png"  # the sloth hugging a vine

# Night Canopy (app/theme.py), as the Windows installer's art (make_wizard_images.py).
PAGE = "#0e1311"
CANOPY = "#1d3428"
TEXT = "#f2f7f3"
MUTED = "#8b9a92"
ACCENT = "#4fd88f"
LABEL_PLATE = "#448160"  # relative luminance 0.178: black text 4.56:1, white text 4.61:1

WIDTH, HEIGHT = 640, 400  # the window's content, in points
ICON_SIZE = 128
APP = (170, 190)  # icon centres, shared with dmg_settings.py
APPLICATIONS = (470, 190)
LABEL_TOP = APP[1] + ICON_SIZE // 2 + 6  # where Finder starts the name under a 128 pt icon
FONTS = ["SF Pro Display", "Helvetica Neue", "Segoe UI", "Noto Sans", "DejaVu Sans"]


def draw(scale: int):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                               QRadialGradient)

    w, h = WIDTH * scale, HEIGHT * scale
    image = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(scale, scale)

    p.fillRect(QRectF(0, 0, WIDTH, HEIGHT), QColor(PAGE))
    fall = QLinearGradient(0, 0, 0, HEIGHT)  # the canopy glow rising from the bottom
    fall.setColorAt(0.0, QColor(PAGE))
    fall.setColorAt(0.5, QColor(PAGE))
    canopy = QColor(CANOPY)
    canopy.setAlpha(170)
    fall.setColorAt(1.0, canopy)
    p.fillRect(QRectF(0, 0, WIDTH, HEIGHT), fall)

    # A soft mint glow behind each icon, so they sit on something rather than float.
    for cx, cy in (APP, APPLICATIONS):
        glow = QRadialGradient(QPointF(cx, cy), ICON_SIZE * 0.85)
        glow.setColorAt(0.0, QColor(79, 216, 143, 40))
        glow.setColorAt(1.0, QColor(79, 216, 143, 0))
        p.fillRect(QRectF(cx - ICON_SIZE, cy - ICON_SIZE, ICON_SIZE * 2, ICON_SIZE * 2), glow)
        plate = QRectF(cx - 72, LABEL_TOP - 3, 144, 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(LABEL_PLATE))
        p.drawRoundedRect(plate, 12, 12)

    title = QFont()
    title.setFamilies(FONTS)
    title.setPixelSize(22)
    title.setWeight(QFont.Weight.DemiBold)
    p.setFont(title)
    p.setPen(QColor(TEXT))
    p.drawText(QRectF(0, 26, WIDTH, 34), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
               "Drag SprigCast into Applications")
    small = QFont()
    small.setFamilies(FONTS)
    small.setPixelSize(13)
    p.setFont(small)
    p.setPen(QColor(MUTED))
    p.drawText(QRectF(0, 60, WIDTH, 22), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
               "Then open it from Applications")

    # The arrow: a gentle arc from the app to the folder, in the accent colour.
    left, right, y = APP[0] + ICON_SIZE / 2 + 22, APPLICATIONS[0] - ICON_SIZE / 2 - 22, APP[1]
    arc = QPainterPath(QPointF(left, y + 4))
    arc.quadTo(QPointF((left + right) / 2, y - 26), QPointF(right - 6, y + 2))
    pen = QPen(QColor(ACCENT), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(arc)
    head = QPainterPath(QPointF(right + 4, y + 4))
    head.lineTo(QPointF(right - 14, y - 9))
    head.lineTo(QPointF(right - 10, y + 14))
    head.closeSubpath()
    p.setPen(QPen(QColor(ACCENT), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QBrush(QColor(ACCENT)))
    p.drawPath(head)

    # The sloth on its vine, below the arrow, standing on the bottom edge; the vine fades in at the top.
    picture = QImage(str(MASCOT)).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    fade = QPainter(picture)
    fade.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    ramp = QLinearGradient(0, 0, 0, picture.height() * 0.3)
    ramp.setColorAt(0.0, QColor(0, 0, 0, 0))
    ramp.setColorAt(1.0, QColor(0, 0, 0, 255))
    fade.fillRect(0, 0, picture.width(), round(picture.height() * 0.3), ramp)
    fade.end()
    sh = 165
    sw = sh * picture.width() / picture.height()
    # Area-averaged first, as for the installer: a straight draw from 1024 px leaves specks in the fur.
    shrunk = picture.scaled(round(sw * scale), round(sh * scale), Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
    p.drawImage(QRectF((WIDTH - sw) / 2, HEIGHT - sh, sw, sh), shrunk)
    p.end()
    return image


def main(out: str) -> None:
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 - Qt needs one for painting
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    draw(1).save(str(folder / "background.png"))
    draw(2).save(str(folder / "background@2x.png"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dmg")
