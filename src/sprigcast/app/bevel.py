"""The 3D finish of a raised button (user 2026-12-29 "whole button 3d but the icon line art style", then "better but
dont make it too shiny"): a soft light along its top, darker sides and foot, drawn over the button's own colour.

Only the shading is drawn, never the colour, so one drawing fits every theme, the color-blind set and any plugin's
own button, at any size and corner, sharp at the screen's own scale (Petal's rendered buttons, pc-08/btn3d, are the
look it copies). It keeps to the button's edge, so it never touches the words or the icon. High contrast stays flat.

Light on a slow PC: each size is worked out once and kept (KEEP of them at most), then it is one picture drawn.
"""

from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter, QPixmap

READY, PRESSED, OFF = "ready", "pressed", "off"
# (Petal, BUTTONS3D-SPEC.md "Finish as numbers", matte) by how far in from the edge, as a share of the button's height:
# how light the top is, how dark the foot is and how dark the sides are; then the dark over the whole face.
AT = (0.0, 0.04, 0.06, 0.10, 0.14, 0.20, 0.30)
FINISH = {READY: ((0.13, 0.13, 0.10, 0.06, 0.05, 0.03, 0.0), (0.38, 0.38, 0.36, 0.25, 0.11, 0.03, 0.0), 0.12, 0.0),
          PRESSED: ((0.08, 0.06, 0.04, 0.03, 0.02, 0.01, 0.0), (0.26, 0.20, 0.12, 0.05, 0.03, 0.01, 0.0), 0.10, 0.12),
          OFF: ((0.05, 0.04, 0.03, 0.02, 0.01, 0.0, 0.0), (0.18, 0.14, 0.09, 0.04, 0.02, 0.0, 0.0), 0.06, 0.0)}
SIDE = 0.08  # how far in the sides' shade reaches
TALL = 48  # a taller button's edge gets no wider than this one's
KEEP = 160

_KEPT: OrderedDict[tuple, QPixmap] = OrderedDict()


def flat() -> bool:
    """High contrast keeps the flat buttons with their strong edge."""
    from sprigcast.app import theme

    return theme.colors_in_use == "contrast"


def _draw(w: float, h: float, radius: float, ratio: float, state: str) -> QImage:
    import numpy as np

    top, foot, side, face = FINISH[state]
    across, down = max(1, round(w * ratio)), max(1, round(h * ratio))
    x = (np.arange(across, dtype=np.float32) + 0.5) / ratio - w / 2
    y = (np.arange(down, dtype=np.float32)[:, None] + 0.5) / ratio - h / 2
    # how far each pixel is inside the rounded edge, and which way that edge faces (1 up, -1 down, 0 sideways)
    qx, qy = np.abs(x) - (w / 2 - radius), np.abs(y) - (h / 2 - radius)
    ox, oy = np.maximum(qx, 0), np.maximum(qy, 0)
    out = np.hypot(ox, oy)
    inside = radius - out - np.minimum(np.maximum(qx, qy), 0)
    corner = (qx > 0) & (qy > 0)
    up = np.where(corner, oy / np.maximum(out, 1e-6), (qy >= qx).astype(np.float32)) * -np.sign(y)
    tall = min(h, TALL)
    deep = np.maximum(inside, 0) / tall
    white = np.interp(deep, AT, top).astype(np.float32) * np.maximum(up, 0)
    black = (np.interp(deep, AT, foot).astype(np.float32) * np.maximum(-up, 0)
             + side * np.clip(1 - deep / SIDE, 0, 1) * (1 - np.abs(up)))
    black = 1 - (1 - black) * (1 - face)
    alpha = white + black * (1 - white)  # the light over the dark
    cover = np.clip(inside * ratio + 0.5, 0, 1)
    pixels = np.empty((down, across, 4), dtype=np.uint8)
    pixels[..., :3] = np.round(white * cover * 255)[..., None]
    pixels[..., 3] = np.round(alpha * cover * 255)
    return QImage(pixels.data, across, down, across * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()


def picture(w: float, h: float, radius: float, ratio: float, state: str = READY) -> QPixmap:
    """The finish for a w x h button, at the screen's scale."""
    key = (w, h, radius, ratio, state)
    found = _KEPT.get(key)
    if found is None:
        found = QPixmap.fromImage(_draw(w, h, radius, ratio, state))
        found.setDevicePixelRatio(ratio)
        _KEPT[key] = found
        if len(_KEPT) > KEEP:
            _KEPT.popitem(last=False)
    else:
        _KEPT.move_to_end(key)
    return found


def paint(p: QPainter, rect: QRectF, radius: float, state: str = READY) -> None:
    """Draw the finish over a button's face already painted at `rect`."""
    if flat() or rect.width() < 8 or rect.height() < 8:
        return
    w, h = rect.width(), rect.height()
    p.drawPixmap(QPointF(rect.topLeft()), picture(w, h, min(radius, w / 2, h / 2), p.device().devicePixelRatioF(), state))
