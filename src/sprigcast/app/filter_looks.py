"""Quick Looks in the Filters window (Petal's Build pop-ups, user OK 2026-12-17/22: "Quick Looks only set existing
filters"). A look is a few values for the Tone filter (and Crisp's sharpness for Crisp), set over Tone's defaults; it
adds no filter kind of its own. None puts Tone back to its defaults. The tiles are a drawn sample, tinted the way each
look leans (an illustration: the Before and After picture above shows the real thing)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tt

TONE, CRISP = "color_correction", "sharpen"


@dataclass(frozen=True)
class Look:
    key: str
    name: str
    tone: dict = field(default_factory=dict)  # over Tone's defaults
    sharpness: float | None = None  # Crisp's, for the Crisp look only


LOOKS = (
    Look("none", "None"),
    Look("cozy", "Cozy", {"brightness": 0.03, "contrast": 0.1, "saturation": 0.15, "color": "#ffe6c8"}),
    Look("bright", "Bright", {"brightness": 0.08, "contrast": 0.12, "saturation": 0.1}),
    Look("crisp", "Crisp", {"contrast": 0.25, "saturation": 0.2}, sharpness=0.15),
    Look("soft", "Soft Glow", {"brightness": 0.05, "contrast": -0.15, "saturation": 0.05, "color": "#fff0ea"}),
    Look("bw", "Black & White", {"saturation": -1.0, "contrast": 0.15}),
)


def tone_defaults() -> dict:
    from sprigcast.core.filters import filter_kind

    info = filter_kind(TONE)
    return dict(info.defaults) if info is not None else {}


def tone_for(look: Look) -> dict:
    return {**tone_defaults(), **look.tone}


def look_of(filters: list) -> str | None:
    """The look these filters are set to now (Tone exactly as the look sets it), or None."""
    tone = next((f for f in filters if f.kind == TONE), None)
    crisp = next((f for f in filters if f.kind == CRISP), None)
    base = tone_defaults()
    for look in LOOKS:
        want = tone_for(look)
        now = {**base, **(tone.settings if tone is not None else {})}
        if any(_differs(now.get(k), v) for k, v in want.items()):
            continue
        if look.sharpness is not None and (crisp is None or _differs(crisp.settings.get("sharpness"), look.sharpness)):
            continue
        if look.key == "none" and tone is not None and not tone.enabled:
            continue
        return look.key
    return None


def _differs(a, b) -> bool:
    if isinstance(b, float) or isinstance(a, float):
        try:
            return abs(float(a) - float(b)) > 1e-6
        except (TypeError, ValueError):
            return True
    return str(a).lower() != str(b).lower()


def _shade(rgb: tuple[int, int, int], look: Look) -> QColor:
    """A sample colour leaning the way the look does (contrast, brightness, saturation, the warm multiply)."""
    t = tone_for(look)
    r, g, b = rgb
    tint = QColor(str(t.get("color", "#ffffff")))
    out = []
    grey = (r + g + b) / 3
    for c, m in ((r, tint.red()), (g, tint.green()), (b, tint.blue())):
        c = grey + (c - grey) * (1 + float(t.get("saturation", 0.0)))
        c = (c - 128) * (1 + float(t.get("contrast", 0.0)) / 2) + 128 + float(t.get("brightness", 0.0)) * 255
        out.append(max(0, min(255, round(c * m / 255))))
    return QColor(*out)


def sample(look: Look, width: int, height: int, ratio: float) -> QPixmap:
    """The drawn sample for a look: a back wall, a head and shoulders, in the look's lean."""
    pix = QPixmap(max(1, round(width * ratio)), max(1, round(height * ratio)))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(0, 0, width, height)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_shade((82, 112, 96), look))
    p.drawRoundedRect(box, 10, 10)
    p.setClipRect(box)
    head = QRectF(width / 2 - height * 0.19, height * 0.18, height * 0.38, height * 0.38)
    if look.key == "soft":  # its glow: a soft edge round the head
        glow = QRadialGradient(head.center(), head.width() * 0.75)
        glow.setColorAt(0.6, _shade((236, 180, 140), look))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(glow)
        p.drawEllipse(head.adjusted(-head.width() * 0.2, -head.width() * 0.2, head.width() * 0.2, head.width() * 0.2))
    else:
        p.setBrush(_shade((236, 180, 140), look))
        p.drawEllipse(head)
    p.setBrush(_shade((62, 86, 150), look))
    p.drawEllipse(QRectF(width / 2 - height * 0.55, height * 0.66, height * 1.1, height * 0.8))
    p.end()
    return pix


class LookTile(QAbstractButton):
    """A look: its sample over its name, ringed when it's the look the filters are set to."""

    TALL = 92

    def __init__(self, look: Look):
        super().__init__()
        self.look = look
        self.setText(tt(look.name))
        self.setAccessibleName(self.text())
        self.setToolTip(self.text())
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.TALL)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(64)
        self._pix: tuple | None = None

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(76, self.TALL)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        picked = self.isChecked()
        edge = theme.TEXT_BRIGHT if picked else theme.ACCENT if self.hasFocus() else theme.CARD_EDGE
        p.setBrush(QColor(theme.RAISED_HOVER if self.underMouse() and not picked else theme.RAISED))
        p.setPen(QPen(QColor(edge), 2 if picked else 1))
        p.drawRoundedRect(self.rect().toRectF().adjusted(1.5, 1.5, -1.5, -1.5), 12, 12)
        w, h = self.width() - 14, 50
        ratio = max(1.0, self.devicePixelRatioF())
        if self._pix is None or self._pix[0] != (w, ratio, theme.mode_in_use):
            self._pix = ((w, ratio, theme.mode_in_use), sample(self.look, w, h, ratio))
        p.drawPixmap(7, 7, self._pix[1])
        font = self.font()
        font.setWeight(font.Weight.ExtraBold)
        font.setPixelSize(13)
        room = self.width() - 8
        if QFontMetrics(font).horizontalAdvance(self.text()) > room:  # a long name on two lines, never cut
            font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(4, 58, room, self.height() - 62), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                   self.text())
        p.end()


class LookGrid(QWidget):
    """The six looks, three across. pick(look) sets the filters; mark(filters) rings the look they're set to."""

    def __init__(self, pick: Callable[[Look], None]):
        super().__init__()
        self.setObjectName("lookGrid")
        self.setStyleSheet("#lookGrid { background: transparent; }")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        self.tiles: dict[str, LookTile] = {}
        for n, look in enumerate(LOOKS):
            tile = self.tiles[look.key] = LookTile(look)
            tile.clicked.connect(lambda _=False, lk=look: pick(lk))
            grid.addWidget(tile, n // 3, n % 3)

    def mark(self, filters: list) -> None:
        now = look_of(filters)
        for key, tile in self.tiles.items():
            tile.setChecked(key == now)
