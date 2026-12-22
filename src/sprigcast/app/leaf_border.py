"""The picked leaf's border, to the pixel (user 2026-12-22 "the border around leaves are not always accurate, make sure
it is accurate to the pixel around the leaf").

    edges()   a leaf's box as the screen pixels its picture covers, so the border is drawn right beside them
    ink_of()  the part of a picture that is really there: a card or text has a few clear pixels round it
    trimmed() a box without that clear rim. Only a thin rim: a chat's empty room above its lines is part of the leaf
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF

SOLID = 127  # alpha from which a pixel counts: a soft shadow's outer half doesn't
RIM_MOST = 14  # source pixels of clear rim left out, at most, on each side
Box = tuple[float, float, float, float]


def ink_of(pixels: np.ndarray | None) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of the solid part of an H x W x 4 picture (alpha last), or None: nothing solid."""
    if pixels is None or pixels.ndim != 3 or pixels.shape[2] != 4:
        return None
    solid = pixels[..., 3] > SOLID
    rows, cols = np.flatnonzero(solid.any(axis=1)), np.flatnonzero(solid.any(axis=0))
    if not len(rows):
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def ink_of_image(image) -> tuple[int, int, int, int] | None:
    from PySide6.QtGui import QImage

    if image is None or image.isNull():
        return None
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = image.width(), image.height()
    return ink_of(np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine())[:, :w * 4].reshape(h, w, 4))


def scaled(ink: Box | None, had: tuple[int, int], size: tuple[int, int]) -> Box | None:
    """An ink read from a picture `had` pixels big, for the same picture `size` big."""
    if ink is None or min(had) <= 0:
        return None
    kx, ky = size[0] / had[0], size[1] / had[1]
    return ink[0] * kx, ink[1] * ky, ink[2] * kx, ink[3] * ky


def trimmed(size: tuple[int, int], crop: tuple[int, int, int, int], ink: Box | None) -> Box:
    """What shares of a cropped box (left, top, right, bottom: 0 to 1) the border goes round."""
    left, top, right, bottom = crop
    w, h = size[0] - left - right, size[1] - top - bottom
    if ink is None or w <= 0 or h <= 0:
        return 0.0, 0.0, 1.0, 1.0
    rims = (ink[0] - left, ink[1] - top, size[0] - right - ink[2], size[1] - bottom - ink[3])
    if max(rims) > RIM_MOST or max(rims[0], rims[2]) > w / 4 or max(rims[1], rims[3]) > h / 4:
        return 0.0, 0.0, 1.0, 1.0
    l, t, r, b = (max(0.0, rim) for rim in rims)
    return l / w, t / h, 1 - r / w, 1 - b / h


def inside(corners: list[QPointF], share: Box) -> list[QPointF]:
    """The box's corners (top-left, top-right, bottom-left, bottom-right) brought in to `share` of it."""
    a, b, c, _d = corners
    along, down = b - a, c - a
    l, t, r, bottom = share
    return [a + along * x + down * y for x, y in ((l, t), (r, t), (l, bottom), (r, bottom))]


def edges(corners: list[QPointF], dpr: float) -> QRectF | None:
    """An unturned box as the whole screen pixels it covers (a pixel is drawn when its middle is inside), or None for
    a turned one."""
    a, b, c, d = corners
    if max(abs(a.y() - b.y()), abs(a.x() - c.x()), abs(d.x() - b.x()), abs(d.y() - c.y())) > 0.01:
        return None

    def snap(v: float) -> float:
        return round(v * dpr) / dpr

    x0, x1 = sorted((snap(a.x()), snap(d.x())))
    y0, y1 = sorted((snap(a.y()), snap(d.y())))
    return QRectF(x0, y0, max(1 / dpr, x1 - x0), max(1 / dpr, y1 - y0))
