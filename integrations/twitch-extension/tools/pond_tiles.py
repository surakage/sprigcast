"""Pond Cast's small pictures for the extension's Pond Cast page (user 2026-12-26: "can we change this to be similar
like acorn toss?"): a raised colour tile with a white line drawing for the cast, each bait and each thing Bits do to
the pond, in the style of Acorn Toss's sound and trouble tiles, and each fishing spot's own summer picture for a move.

tiles(root) -> [("cast.png", bytes), ("bait-worm.png", ...), ("frenzy.png", ...), ("move_marsh.png", ...), ...]
"""
from __future__ import annotations

from pathlib import Path

SIDE = 96
# id -> (top colour, bottom colour, rim, the drawing: SVG path data on a 24 by 24 board, round white lines)
TILES = {
    "cast": ("#7fd4f5", "#3a9fd0", "#1f6f99", "M13 3v11a4.5 4.5 0 1 1-9 0v-1M13 3l3 2M4 13l-1.5 1.5M4 13l1.5 1.5"),
    "bait-worm": ("#f7a8b8", "#e0647f", "#a83a55", "M4 17c2-5 4 1 6-3s3-7 6-3 1 5 4 3"),
    "bait-dough": ("#f6e3b4", "#dcb565", "#a07a2c", "M12 5.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM9.5 10h.01M14 9.5h.01M12.5 13.5h.01M9.5 14.5h.01"),
    "bait-bug": ("#d5f08a", "#93c93f", "#5d8a1c", "M12 9c-2 0-3.5 2.2-3.5 5s1.5 5 3.5 5 3.5-2.2 3.5-5S14 9 12 9zM12 9V6.5M10 6l-1.5-2M14 6l1.5-2M8.5 12.5 5 11M15.5 12.5 19 11M8.5 15.5 5.5 17.5M15.5 15.5l3 2"),
    "bait-shrimp": ("#ffc0a0", "#f08055", "#b04e2a", "M17 7.5c-5-2.5-11 .5-11 6 0 3 2.2 5 5 5 2 0 3.5-1.2 3.5-3M17 7.5l3.5-1.5M17 7.5l2.5 3M8 17.5l-2 2.5M11.5 18.5l-.5 3M13 11h.01"),
    "bait-honey": ("#ffe08a", "#f2b22e", "#a8740c", "M12 3.5c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11zM9.5 15a2.5 2.5 0 0 0 2.5 2.5"),
    "bait-star": ("#c9b6ff", "#8a63f0", "#5636b0", "M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z"),
    "frenzy": ("#ffb37a", "#f0702e", "#a8440f", "M3 9c2-3 5.5-3.5 8-1.5L13.5 6v7L11 11.5C8.500 13.500 5 13 3 9zM11 17c2-3 5.500-3.500 8-1.500L21.500 14v7L19 19.500c-2.500 2-6 1.500-8-2.500zM6 8.800h.01M14 16.800h.01"),
    "monster": ("#9be3c0", "#3fae7f", "#1d7550", "M5 20v-8a7 7 0 0 1 14 0v8l-2.300-2-2.400 2-2.300-2-2.300 2-2.400-2zM9.500 11.500h.01M14.500 11.500h.01M10 15c1.300 1 2.700 1 4 0"),
    "prank_splash": ("#8fd0ff", "#3d8fe0", "#1f5fa8", "M12 4c2.500 3.200 4 5.300 4 7.300a4 4 0 0 1-8 0c0-2 1.500-4.100 4-7.300zM5 15l-2 2.500M19 15l2 2.500M8 18.500 7 21M16 18.500l1 2.500M12 18v3"),
    "prank_fish": ("#7fe0d8", "#2aa89c", "#147068", "M2.500 12c3.500-6 10.500-7 15-3.500l4-3v13l-4-3c-4.500 3.500-11.500 2.500-15-3.500zM7.500 11h.01M12 9.500c1 1.500 1 3.500 0 5"),
    "bait_all": ("#ffb0d0", "#e85a94", "#a82e62", "M4.500 11h15v9h-15zM3.500 7.500h17V11h-17zM12 7.500V20M12 7.500C10 3.500 6 5 8 7.500M12 7.500c2-4 6-2.500 4 0"),
    "tournament": ("#ffe08a", "#f2b22e", "#a8740c", "M8 4h8v5a4 4 0 0 1-8 0zM8 6H5c0 3 1 4.500 3.200 4.500M16 6h3c0 3-1 4.500-3.200 4.500M12 13v4M8.500 20h7M9.500 17h5"),
    "weather_rain": ("#a9c4e8", "#5f86c4", "#36588f", "M7 14a4 4 0 1 1 1-7.900 5 5 0 0 1 9.300 2A3 3 0 0 1 17 14zM8 17l-1 3M12 17l-1 3M16 17l-1 3"),
    "weather_fog": ("#d3dbe2", "#98a6b3", "#66737f", "M4 8h13M7 12h13M4 16h11M8 20h10"),
    "weather_snow": ("#d8f0ff", "#8fc4ee", "#5590c0", "M12 3v18M4.200 7.500l15.600 9M19.800 7.500l-15.600 9M12 6l-2-2M12 6l2-2M12 18l-2 2M12 18l2 2"),
    "weather_storm": ("#a8a6d8", "#5c58a8", "#383478", "M7 13a4 4 0 1 1 1-7.900 5 5 0 0 1 9.300 2A3 3 0 0 1 17 13zM13 12l-3.500 4.500h4L11 21"),
    "night": ("#8f95e8", "#3d43a8", "#232878", "M20 14.500A8 8 0 1 1 9.500 4a6.500 6.500 0 0 0 10.500 10.500zM16 4.500v3M14.500 6h3"),
}
SPOT_OF = {"move_garden": "garden", "move_marsh": "marsh", "move_lantern": "lantern", "move_pine": "pine", "move_cove": "cove"}


def _png(image) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def _tile(top: str, bottom: str, rim: str, drawing: str):
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
    from PySide6.QtSvg import QSvgRenderer

    image = QImage(192, 192, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QPainterPath()
    box.addRoundedRect(QRectF(5, 5, 182, 182), 55, 55)
    fill = QLinearGradient(0, 5, 0, 187)
    fill.setColorAt(0.0, QColor(top))
    fill.setColorAt(1.0, QColor(bottom))
    p.setPen(QPen(QColor(rim), 6))
    p.setBrush(fill)
    p.drawPath(box)
    p.setPen(QPen(QColor(255, 255, 255, 128), 5))  # the light line inside the top
    p.drawLine(40, 12, 152, 12)
    for colour, width, shift in ((rim, 3.4, 0.5), ("#ffffff", 2.0, 0.0)):  # a dark edge under the white lines
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{colour}" '
               f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"><path d="{drawing}"/></svg>')
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(30, 30 + shift * 8, 132, 132))
    p.end()
    return image.scaled(SIDE, SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def _spot(path: Path):
    """A fishing spot's own picture, cut square from its middle, with the tiles' round corners and rim."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    photo = QImage(str(path))
    if photo.isNull():
        return None
    side = min(photo.width(), photo.height())
    cut = photo.copy((photo.width() - side) // 2, (photo.height() - side) // 2, side, side)
    image = QImage(192, 192, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    box = QPainterPath()
    box.addRoundedRect(QRectF(5, 5, 182, 182), 55, 55)
    p.setClipPath(box)
    p.drawImage(QRectF(5, 5, 182, 182), cut)
    p.setClipping(False)
    p.setPen(QPen(QColor("#22352c"), 6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(box)
    p.end()
    return image.scaled(SIDE, SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def tiles(root: Path) -> list[tuple[str, bytes]]:
    files = [(f"{name}.png", _png(_tile(*row))) for name, row in TILES.items()]
    ponds = root / "src" / "sprigcast" / "store" / "assets" / "pond_cast" / "ponds"
    for name, spot in SPOT_OF.items():
        image = _spot(ponds / f"{spot}-summer-day.webp")
        if image is not None:
            files.append((f"{name}.png", _png(image)))
    return files
