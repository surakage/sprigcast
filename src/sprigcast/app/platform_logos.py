"""Each platform's official logo on a tile of its own colour, wherever a place shows (Destinations, Get started,
+ Add, Show all, Settings › Going Live › Destinations, the Chat panel).

The logo shapes are from Simple Icons (CC0 1.0); each logo is its owner's trademark, shown here only to say where
a place streams to. Platforms without a logo here keep two letters on their colour. Tiles are drawn once per
platform, size and screen scale.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from sprigcast.core.lang import tr

# Simple Icons paths, on a 24 x 24 box.
LOGOS = {
    "twitch": (
        "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z"),
    "youtube": (
        "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"),
    "kick": (
        "M1.333 0h8v5.333H12V2.667h2.667V0h8v8H20v2.667h-2.667v2.666H20V16h2.667v8h-8v-2.667H12v-2.666H9.333V24h-8Z"),
    "tiktok": (
        "M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z"),
    "discord": (  # (Simple Icons, CC0) the account's sign-in
        "M20.317 4.3698a19.7913 19.7913 0 00-4.8851-1.5152.0741.0741 0 00-.0785.0371c-.211.3753-.4447.8648-.6083 1.2495-1.8447-.2762-3.68-.2762-5.4868 0-.1636-.3933-.4058-.8742-.6177-1.2495a.077.077 0 00-.0785-.037 19.7363 19.7363 0 00-4.8852 1.515.0699.0699 0 00-.0321.0277C.5334 9.0458-.319 13.5799.0992 18.0578a.0824.0824 0 00.0312.0561c2.0528 1.5076 4.0413 2.4228 5.9929 3.0294a.0777.0777 0 00.0842-.0276c.4616-.6304.8731-1.2952 1.226-1.9942a.076.076 0 00-.0416-.1057c-.6528-.2476-1.2743-.5495-1.8722-.8923a.077.077 0 01-.0076-.1277c.1258-.0943.2517-.1923.3718-.2914a.0743.0743 0 01.0776-.0105c3.9278 1.7933 8.18 1.7933 12.0614 0a.0739.0739 0 01.0785.0095c.1202.099.246.1981.3728.2924a.077.077 0 01-.0066.1276 12.2986 12.2986 0 01-1.873.8914.0766.0766 0 00-.0407.1067c.3604.698.7719 1.3628 1.225 1.9932a.076.076 0 00.0842.0286c1.961-.6067 3.9495-1.5219 6.0023-3.0294a.077.077 0 00.0313-.0552c.5004-5.177-.8382-9.6739-3.5485-13.6604a.061.061 0 00-.0312-.0286zM8.02 15.3312c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9555-2.4189 2.157-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.9555 2.4189-2.1569 2.4189zm7.9748 0c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9554-2.4189 2.1569-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.946 2.4189-2.1568 2.4189Z"),
    "x": (
        "M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z"),
    "facebook": (
        "M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z"),
    "instagram": (
        "M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077"),
}

# platform -> (letters for when there's no logo, tile colour, logo colour)
TILES = {
    "twitch": ("Tw", "#9146ff", "#ffffff"), "youtube": ("Yt", "#ff2d48", "#ffffff"),
    "kick": ("K", "#53fc18", "#0b0f0d"), "tiktok": ("Tt", "#0b0f0d", "#ffffff"),
    "discord": ("Dc", "#5865f2", "#ffffff"),
    "x": ("X", "#0b0f0d", "#ffffff"), "facebook": ("Fb", "#1877f2", "#ffffff"),
    "instagram": ("Ig", "#e1306c", "#ffffff"),
    "chzzk": ("Cz", "#00ffa3", "#0b0f0d"), "mixcloud": ("Mx", "#5000ff", "#ffffff"),
    "niconico": ("Nc", "#252525", "#ffffff"), "restream": ("Rs", "#ff5a1f", "#0b0f0d"),
    "showroom": ("Sr", "#f5c518", "#0b0f0d"), "soop": ("So", "#0545b1", "#ffffff"),
    "beam": ("Be", "#7c5cff", "#ffffff"), "shareplay": ("Sp", "#2ec4b6", "#0b0f0d"),
    "vimeo": ("Vm", "#1ab7ea", "#0b0f0d"), "whowatch": ("Ww", "#ffd43b", "#0b0f0d"),
}
LOGO_SHARE = 0.6  # of the tile's side
DARK_EDGE = "#5d6e66"  # a black tile (TikTok, X) gets an edge so it reads as a tile on a dark panel, as the others do

_made: dict[tuple, QPixmap] = {}


def has_logo(service: str | None) -> bool:
    return (service or "") in LOGOS


def tile(service: str | None, size: int = 32, letters: str = "", fill: str = "", ink: str = "",
         ratio: float = 2.0) -> QPixmap:
    """The platform's tile: its logo (or `letters`) on its colour, rounded. Unknown places use the given
    letters and colours."""
    key = (service or "", size, letters, fill, ink, ratio)
    if key in _made:
        return _made[key]
    known = TILES.get(service or "")
    if known is not None:
        letters, fill, ink = known
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(0.5, 0.5, size - 1, size - 1)
    radius = size * 0.31
    p.setPen(QColor(DARK_EDGE) if QColor(fill).lightness() < 40 else Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill or "#2a3330"))
    p.drawRoundedRect(box, radius, radius)
    if has_logo(service):
        from PySide6.QtSvg import QSvgRenderer

        side = size * LOGO_SHARE
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               f'<path fill="{ink}" d="{LOGOS[service]}"/></svg>')
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF((size - side) / 2, (size - side) / 2, side, side))
    else:
        font = QFont(p.font())
        font.setPixelSize(max(8, round(size * 0.38)))
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(ink or "#f2f7f3"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, letters)
    p.end()
    _made[key] = pix
    return pix


def off(service: str | None, size: int = 32, ratio: float = 2.0) -> QPixmap:
    """The tile switched off: the same tile in grey, so every place's off looks alike (a faded colour tile left
    YouTube's red looking half on and TikTok's black one looking like a bare glyph; user 2026-12-17)."""
    key = ("off", service, size, ratio)
    if key in _made:
        return _made[key]
    from PySide6.QtGui import QImage

    image = tile(service, size, ratio=ratio).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(1.0)  # drawn pixel for pixel below; the ratio goes back on the result
    grey = image.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(QImage.Format.Format_ARGB32)
    grey.setDevicePixelRatio(1.0)
    out = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setOpacity(0.45)
    p.drawImage(0, 0, grey)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.setOpacity(1.0)
    p.drawImage(0, 0, image)  # keep the tile's own rounded shape
    p.end()
    pix = QPixmap.fromImage(out)
    pix.setDevicePixelRatio(ratio)
    _made[key] = pix
    return pix


def toggle_icon(service: str | None, size: int = 24) -> QIcon:
    """A place you switch on or off: its colour tile when on (checked), the grey tile when off or locked."""
    out = QIcon()
    for ratio in (1.0, 2.0, 3.0):
        on, grey = tile(service, size, ratio=ratio), off(service, size, ratio)
        out.addPixmap(on, QIcon.Mode.Normal, QIcon.State.On)
        out.addPixmap(grey, QIcon.Mode.Normal, QIcon.State.Off)
        out.addPixmap(grey, QIcon.Mode.Disabled, QIcon.State.Off)
        out.addPixmap(on, QIcon.Mode.Disabled, QIcon.State.On)
        out.addPixmap(on, QIcon.Mode.Active, QIcon.State.On)
        out.addPixmap(grey, QIcon.Mode.Active, QIcon.State.Off)
        out.addPixmap(on, QIcon.Mode.Selected, QIcon.State.On)
        out.addPixmap(grey, QIcon.Mode.Selected, QIcon.State.Off)
    return out


def icon(service: str | None, size: int = 20, letters: str = "") -> QIcon:
    """The tile as an icon for menus, lists and drop-downs, sharp at 1x to 3x. A place without its own tile
    shows `letters` on the same neutral tile Destinations uses."""
    from sprigcast.app import theme

    out = QIcon()
    for ratio in (1.0, 2.0, 3.0):
        out.addPixmap(tile(service, size, letters, theme.RAISED_HOVER, theme.TEXT, ratio))
    return out


def mark(service: str, size: int = 18, ratio: float = 2.0) -> QPixmap:
    """The platform's logo alone, in its own colour (no tile): the Chat board's header and lines (Version 1,
    logos only). A place without a logo gets its letters on the neutral tile instead."""
    key = ("mark", service, size, ratio)
    if key in _made:
        return _made[key]
    if not has_logo(service):
        from sprigcast.app import theme

        return tile(service, size, (TILES.get(service) or (service[:2].title(),))[0], theme.RAISED_HOVER, theme.TEXT,
                    ratio)
    from PySide6.QtSvg import QSvgRenderer

    colour = TILES[service][1] if service in TILES else "#ffffff"
    if QColor(colour).lightness() < 40:  # a black logo (TikTok) on a dark panel: white instead
        colour = "#ffffff"
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="{colour}" d="{LOGOS[service]}"/></svg>'
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    _made[key] = pix
    return pix
