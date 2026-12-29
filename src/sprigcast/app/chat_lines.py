"""The Chat panel's Classic look (Petal pc-08 LIVE2-SPEC, user 12-29 "look cleaner"): logo, name, badges and the time
on one line, the words under it. The same person twice within a minute has no second name. A line that says your name
has a green edge and tint; a bot's words are gray, two lines then More; follows and subs are a slim chip.

Each message stays one block of the page (chat_panel.ChatView counts on it): the words follow a line break inside it.
What sits behind the words (tints, chips, the hover fill) and the times are painted, never part of the page."""

from __future__ import annotations

import html
import re
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap

from sprigcast.app import icons, platform_logos, theme
from sprigcast.chat import ChatMessage, readable_colour
from sprigcast.core.lang import tr, tt

LEFT, INDENT, RIGHT = 10, 22, 10  # a line's edges, and how far the words sit in under the name
LOGO, NAME_PX, WORDS_PX = 15, 13, 14
CHIP_LEFT, CHIP_PAD = 20, 8
TOGETHER_S = 60  # the same person again within this: no second name
MORE_LINK = "chatmore:"  # a long bot line's More
BOT_LINES = 2


def is_bot(message: ChatMessage) -> bool:
    from sprigcast import ignored

    return message.ignored in (ignored.BOT, ignored.YOUR_BOT)


def together(before: ChatMessage | None, message: ChatMessage, names: frozenset[str] = frozenset()) -> bool:
    """Is this the same person going on, so it needs no name of its own?"""
    from sprigcast.app.chat_panel import mentions

    return (before is not None and not before.notice and not message.notice and before.platform == message.platform
            and before.user == message.user and 0 <= (message.at or 0) - (before.at or 0) < TOGETHER_S
            and not mentions(message.text, names) and not mentions(before.text, names))


def _icon(name: str, size: int = 13) -> str:
    return f"<img src='chaticon:{name}' width={size} height={size} align=middle>"


def _tag(kind: str) -> str:
    words, width = _tag_size(kind)
    return f"<img src='chattag:{kind}' width={width} height=17 align=middle alt='{html.escape(words)}'>"


def _tag_font() -> QFont:
    font = QFont()
    font.setPixelSize(11)
    font.setWeight(QFont.Weight.ExtraBold)
    return font


def _tag_size(kind: str) -> tuple[str, int]:
    words = tt("First Chat") if kind == "first" else tt("Bot")
    return words, QFontMetrics(_tag_font()).horizontalAdvance(words) + 14


def _first_fill() -> str:
    return theme.mix(theme.PANEL, theme.ACCENT, 0.24)


def _event_icon(message: ChatMessage) -> str:
    kind = f"{message.kind} {message.event}".lower()
    return "heart" if "follow" in kind else "people" if "raid" in kind else "star"


def _whole(body: str) -> str:
    """A command stays in one piece: lines never end between "!" and its word."""
    return re.sub(r"(<[^>]*>)|!(?=\w)", lambda m: m.group(1) or "!&#8288;", body)


def _cut(message: ChatMessage, room: int, emote: int) -> ChatMessage:
    """The message with only the words that fill BOT_LINES lines of `room` px; itself when they all fit."""
    font = QFont()
    font.setPixelSize(WORDS_PX)
    font.setWeight(QFont.Weight.DemiBold)
    metrics = QFontMetrics(font)
    space, dots = metrics.horizontalAdvance(" "), metrics.horizontalAdvance("…")
    pictures = {start: end for start, end, _id in message.emotes}
    line, x, at = 1, 0, 0
    text = message.text
    while at < len(text):
        stop = pictures[at] + 1 if at in pictures else (text.find(" ", at) if " " in text[at:] else len(text))
        wide = emote if at in pictures else metrics.horizontalAdvance(text[at:stop])
        least = dots if line == BOT_LINES and text[stop:].strip() else 0  # (the "…" has to fit too)
        if x and x + wide + least > room:
            line, x = line + 1, 0
            if line > BOT_LINES:
                return replace(message, text=text[:at].rstrip() + "…", emotes=[e for e in message.emotes if e[1] < at])
        x += wide + space
        at = stop
        while at < len(text) and text[at] == " ":
            at += 1
    return message


def line_html(message: ChatMessage, before: ChatMessage | None, mark: bool, names: frozenset[str], look, room: int,
              opened: bool) -> str:
    """One message as rich text. room: the words' width in px, for a bot's cut; opened: its More was pressed."""
    from sprigcast.app.chat_panel import USER_LINK, _body

    if message.notice:
        return (f"<p><span style='color:{theme.TEXT}; font-size:13px; font-weight:700'>"
                f"<img src='chatevent:{_event_icon(message)}' width={INDENT} height=15 align=middle>{_whole(_body(message, look.emote))}</span></p>")
    colour = theme.ink_on(readable_colour(message.color, message.user), theme.PANEL) if look.colors else theme.TEXT_BRIGHT
    bot = is_bot(message)
    head = ""
    if not together(before, message, names):
        if mark and look.logos:
            head = f"<img src='chatlogo:{message.platform}' width={INDENT} height={LOGO} align=middle>"
        ink = theme.MUTED if bot else colour
        head += (f"<a href='{USER_LINK}' style='text-decoration:none'><span style='color:{ink}; font-size:{NAME_PX}px;"
                 f" font-weight:900'>{html.escape(message.user)}</span></a>")
        if look.badges:
            for badge, name in (("broadcaster", "owner"), ("moderator", "mod"), ("vip", "vip")):
                if badge in message.badges:
                    head += "&nbsp; " + _icon(name)
                    break
            if "first" in message.badges:
                head += "&nbsp; " + _tag("first")
            if bot:
                head += "&nbsp; " + _tag("bot")
        head += "<br>"
    more = ""
    if bot and not opened:
        short = _cut(message, room, look.emote)
        if short is not message:
            message, more = short, (f"<br><a href='{MORE_LINK}{id(message)}' style='text-decoration:none'><span"
                                    f" style='color:{theme.INFO}; font-size:12px; font-weight:800'>{tt('More')}</span></a>")
    body = _whole(_body(message, look.emote))
    if message.action:
        body = f"<i>{body}</i>"
    ink = theme.MUTED if bot else colour if message.action else theme.TEXT_BRIGHT
    return f"<p>{head}<span style='color:{ink}; font-size:{WORDS_PX}px; font-weight:600'>{body}</span>{more}</p>"


def shape(fmt, message: ChatMessage, before: ChatMessage | None, mark: bool, names: frozenset[str]) -> None:
    """The block's edges and the room over it (Qt gives two lines the larger of the two margins that meet)."""
    from sprigcast.app.chat_panel import mentions

    fmt.clearBackground()
    if message.notice:
        top, bottom, left, indent = CHIP_PAD + 7, CHIP_PAD + 7, CHIP_LEFT + INDENT, -INDENT
    else:
        named = not together(before, message, names)
        room = 16 if mentions(message.text, names) else 12
        top, bottom = (room if named else 2), (16 if room == 16 else 2)
        left, indent = (LEFT + INDENT, -INDENT if named else 0) if mark else (LEFT, 0)
    fmt.setTopMargin(top)
    fmt.setBottomMargin(bottom)
    fmt.setLeftMargin(left)
    fmt.setRightMargin(CHIP_LEFT + (INDENT if mark else 0) if message.notice else RIGHT)  # (its logo: paint)
    fmt.setTextIndent(indent)


def picture(scheme: str, name: str, ratio: float) -> QPixmap | None:
    """The page's own small pictures: a platform's logo with the gap after it, a badge, a tag."""
    if scheme == "chatlogo":
        out = _blank(INDENT, LOGO, ratio)
        p = QPainter(out)
        p.drawPixmap(0, 0, platform_logos.tile(name, LOGO, ratio=ratio))
        p.end()
        return out
    if scheme == "chatevent":  # an event's icon with the gap after it
        out = _blank(INDENT, 15, ratio)
        p = QPainter(out)
        p.drawPixmap(0, 0, picture("chaticon", name, ratio))
        p.end()
        return out
    if scheme == "chaticon":
        drawn, ink = {"mod": ("outline:shield", theme.ACCENT), "owner": ("outline:live", theme.LIVE_TEXT),
                      "vip": ("outline:star", theme.INFO), "heart": ("outline:heart", theme.LIVE_TEXT),
                      "people": ("outline:people", theme.INFO)}.get(name, ("outline:star", theme.ink_on("#c79bff", theme.RAISED)))
        return icons.pixmap(drawn, ink, 15 if name in ("heart", "people", "star") else 13, ratio)
    if scheme == "chattag":
        words, width = _tag_size(name)
        out = _blank(width, 17, ratio)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(_first_fill() if name == "first" else theme.RAISED))
        p.drawRoundedRect(QRectF(0, 0, width, 17), 8.5, 8.5)
        p.setPen(QColor(theme.ink_on(theme.ACCENT, _first_fill()) if name == "first" else theme.MUTED))
        p.setFont(_tag_font())
        p.drawText(QRectF(0, 0, width, 17), Qt.AlignmentFlag.AlignCenter, words)
        p.end()
        return out
    return None


def _blank(width: int, height: int, ratio: float) -> QPixmap:
    out = QPixmap(round(width * ratio), round(height * ratio))
    out.setDevicePixelRatio(ratio)
    out.fill(Qt.GlobalColor.transparent)
    return out


def paint(view, event) -> None:
    """Behind the words: the tint of a line that says your name, an event's chip, the line under the pointer; and
    each line's time at its right."""
    from sprigcast.app.chat_panel import clock, mentions

    document = view.document()
    if document.blockCount() != len(view.messages):
        return
    p = QPainter(view.viewport())
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont(view.font())
    font.setPixelSize(11)
    font.setWeight(QFont.Weight.Bold)
    p.setFont(font)
    layout, shift = document.documentLayout(), -view.verticalScrollBar().value()
    top, bottom, width = event.rect().top(), event.rect().bottom(), view.viewport().width()
    block = view.cursorForPosition(event.rect().topLeft()).block()
    number = block.blockNumber()
    before = view.messages[number - 1] if number > 0 else None
    while block.isValid():
        message = view.messages[number]
        box = layout.blockBoundingRect(block).translated(0, shift)
        if box.top() > bottom:
            break
        words = block.layout().boundingRect().translated(0, box.top())
        if words.bottom() + CHIP_PAD >= top:
            if message.notice:
                chip = QRectF(8.5, words.top() - CHIP_PAD + 0.5, width - 17, words.height() + 2 * CHIP_PAD - 1)
                p.setPen(QPen(QColor(theme.PANE_LINE), 1))
                p.setBrush(QColor(theme.RAISED))
                p.drawRoundedRect(chip, min(16, chip.height() / 2), min(16, chip.height() / 2))
                if view.mixed and view.look.logos:
                    p.drawPixmap(QPointF(round(width - CHIP_LEFT - LOGO), round(chip.center().y() - LOGO / 2)),
                                 platform_logos.tile(message.platform, LOGO, ratio=view.devicePixelRatioF()))
            else:
                area = QRectF(0, words.top() - 6, width, words.height() + 13)
                if mentions(message.text, view.names):
                    _tint(p, area)
                elif number == view.hovered:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(theme.RAISED))
                    p.drawRoundedRect(area.adjusted(0, 2, 0, -2), 9, 9)
                if view.look.times and message.at and number != view.hovered and not together(before, message, view.names):
                    p.setPen(QColor(theme.MUTED))
                    p.drawText(QRectF(0, words.top(), width - RIGHT, 19),
                               Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, clock(message.at))
        before = message
        block, number = block.next(), number + 1
    p.end()


def _tint(p: QPainter, area: QRectF) -> None:
    fill = QColor(theme.ACCENT)
    fill.setAlpha(30)
    whole = QPainterPath()
    whole.addRoundedRect(area, 9, 9)
    p.fillPath(whole, fill)
    p.save()
    p.setClipRect(QRectF(area.left(), area.top(), 3, area.height()))
    p.fillPath(whole, QColor(theme.ACCENT))
    p.restore()


def name_line(view, block) -> float:
    """The y of the middle of a message's first line, in the view."""
    box = view.document().documentLayout().blockBoundingRect(block)
    return QPointF(0, box.top() - view.verticalScrollBar().value()).y() + block.layout().boundingRect().top() + 10


EMOJI = ("😀 😂 🤣 😊 😍 😎 🥳 😭 😅 😴 🤔 😮 😱 😡 🙏 👏 👍 👎 👀 💪 🔥 ✨ 🎉 💯 "
         "❤️ 💚 💜 💛 🌿 🌸 🍀 🦥 🎮 🎵 🏆 👑 ☕ 🍕 🌙 ⭐").split()


def emoji_menu(parent, picked):
    """A small sheet of everyday emoji over the Message box; picked(emoji) types it."""
    from PySide6.QtWidgets import QFrame, QGridLayout, QPushButton

    sheet = QFrame(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
    sheet.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    sheet.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    sheet.setObjectName("chatEmoji")
    sheet.setAccessibleName(tr("Emoji"))
    sheet.setStyleSheet(f"#chatEmoji {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 12px; }}"
                        "#chatEmoji QPushButton { background: transparent; border: none; border-radius: 8px; padding: 0;"
                        " min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; font-size: 18px; }"
                        f"#chatEmoji QPushButton:hover, #chatEmoji QPushButton:focus {{ background: {theme.RAISED}; }}")
    grid = QGridLayout(sheet)
    grid.setContentsMargins(8, 8, 8, 8)
    grid.setSpacing(2)
    for i, sign in enumerate(EMOJI):
        key = QPushButton(sign)
        key.setFont(theme.colour_emoji(key.font()))
        key.clicked.connect(lambda _=False, s=sign: (picked(s), sheet.close()))
        grid.addWidget(key, i // 8, i % 8)
    sheet.adjustSize()
    return sheet
