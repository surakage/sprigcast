"""The Chat panel's own small parts (Petal CHAT-SETUP-SPEC, user OK 2026-12-29): the Connect Your Chat page, a
platform's logo with its dot, the one bar for a platform that needs you, and the Hide From Chat pop-up."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import CardDialog
from sprigcast.app.live_panel import FlowLayout
from sprigcast.app.moderation_pages import Card, button, mini_x, words
from sprigcast.core.lang import tr, tt

ROW, ROW_SHORT = 58, 44  # a platform's card on the Connect page; on a short panel
SHORT = 330  # a Connect page this tall or less is short
NARROW = 290  # and narrower than this is narrow


def link_button(text: str) -> QPushButton:
    """Green words that do something: no pill."""
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    b.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.ACCENT}; font-size: 13px;"
                    " font-weight: 800; padding: 4px 6px; min-height: 20px; max-height: 20px; }"
                    f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
    return b


class ConnectPage(QScrollArea):
    """Nothing to read yet: a card per platform with its Sign In, and Paste a Chat Link."""

    def __init__(self, places: list[tuple[str, str, str, Callable[[], None]]], paste: Callable[[], None]):
        """places: (platform, its name, the button's words, what the button does)."""
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea, #connectPage { background: transparent; border: none; }"
                           " QScrollArea > QWidget#qt_scrollarea_viewport { background: transparent; }"
                           f"#connectCard {{ background: {theme.RAISED}; border: 1px solid {theme.CARD_EDGE};"
                           " border-radius: 12px; }" + theme.SCROLL_BARS)
        page = QWidget()
        page.setObjectName("connectPage")
        box = self._box = QVBoxLayout(page)
        box.setContentsMargins(6, 6, 6, 6)
        box.addStretch(1)
        self.title = words(tr("Connect Your Chat"), 18, 900, theme.TEXT_BRIGHT)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        box.addWidget(self.title)
        self.cards: list[QFrame] = []
        self.buttons: dict[str, QPushButton] = {}
        for platform, name, does, run in places:
            card = QFrame()
            card.setObjectName("connectCard")
            line = QHBoxLayout(card)
            line.setContentsMargins(12, 0, 12, 0)
            line.setSpacing(12)
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(platform, 28))
            mark.setStyleSheet("background: transparent;")
            line.addWidget(mark)
            line.addWidget(words(name, 14, 800, theme.TEXT_BRIGHT))
            line.addStretch(1)
            press = button(does, "good" if does == "Sign In" else "plain")
            press.setAccessibleName(f"{press.text()}: {name}")
            press.clicked.connect(lambda _=False, r=run: r())
            line.addWidget(press)
            self.buttons[platform] = press
            self.cards.append(card)
            box.addWidget(card)
        self.paste = link_button(tr("Paste a Chat Link"))
        self.paste.clicked.connect(lambda _=False: paste())
        box.addWidget(self.paste, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)
        self.setWidget(page)
        self._fit(False)

    def _fit(self, short: bool) -> None:
        self._short = short
        self._box.setSpacing(6 if short else 10)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: {15 if short else 18}px; font-weight: 900;"
                                 f" background: transparent; padding-bottom: {0 if short else 6}px;")
        for card in self.cards:
            card.setFixedHeight(ROW_SHORT if short else ROW)
        self._tight(self.width() < NARROW)

    _narrow = False

    def _tight(self, on: bool) -> None:
        """A narrow panel (Live at 1024): less edge, so no button is cut."""
        self._narrow = on
        self._box.setContentsMargins(0 if on else 6, 6, 2 if on else 6, 6)
        for card, press in zip(self.cards, self.buttons.values()):
            card.layout().setContentsMargins(8 if on else 12, 0, 7 if on else 12, 0)
            card.layout().setSpacing(7 if on else 12)
            style = press.styleSheet().split("/*tight*/")[0]
            press.setStyleSheet(style + ("/*tight*/ QPushButton { padding: 0px 9px; font-size: 13px; }" if on else ""))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        short = self.height() <= SHORT
        if short != self._short:
            self._fit(short)
        elif (self.width() < NARROW) != self._narrow:
            self._tight(not self._narrow)


# A dot is a fill, not words: on Light, WARN (dark enough to read) looked like the green beside it (Petal 12-29).
AMBER = "#e39a0b" if QColor(theme.PANEL).lightnessF() > 0.5 else theme.WARN


class SourceChip(QAbstractButton):
    """One platform on the panel's top line: its logo, and a dot (green: reading, amber: needs you, gray: waiting).
    Faded while you put its lines away."""

    SIZE = QSize(28, 30)

    def __init__(self, platform: str, name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.platform, self.name = platform, name
        self.state, self.shown = "", True
        self.setFixedSize(self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)

    def show_state(self, state: str, tip: str, shown: bool) -> None:
        if (state, shown) != (self.state, self.shown):
            self.state, self.shown = state, shown
            self.update()
        self.setToolTip(tip)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _soft(p, self)
        _logo(p, self.platform, self.rect(), self.shown, self.state)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()


def _soft(p: QPainter, button: QAbstractButton) -> None:
    """The line icons' soft fill under the pointer."""
    if button.underMouse() or button.isDown():
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(128, 128, 128, 90 if button.isDown() else 46))
        p.drawRoundedRect(QRectF(button.rect()).adjusted(0, 1, 0, -1), 9, 9)


def _logo(p: QPainter, platform: str, box, shown: bool, state: str) -> None:
    """A platform's logo in the middle of `box`, its dot at the corner in a ring of the title bar's color."""
    size = 20
    x, y = box.x() + (box.width() - size) / 2 - 1, box.y() + (box.height() - size) / 2 - 1
    p.setOpacity(1.0 if shown else 0.4)
    p.drawPixmap(QPointF(x, y), platform_logos.tile(platform, size, ratio=p.device().devicePixelRatioF() or 2.0))
    p.setOpacity(1.0)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.PANE_TITLE))
    p.drawEllipse(QRectF(x + size - 8, y + size - 8, 12, 12))
    p.setBrush(QColor({"live": theme.ACCENT, "needs": AMBER}.get(state, theme.MUTED)))
    p.drawEllipse(QRectF(x + size - 6, y + size - 6, 8, 8))


class LogosFold(QAbstractButton):
    """A narrow chat's platforms in one: the first logo and how many there are; a click lists them."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.platform, self.count, self.state = "", 0, ""
        self.setFixedSize(42, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr("Channels"))
        self.setToolTip(tr("Channels"))

    def show_state(self, chips: list[SourceChip]) -> None:
        """The one that needs you shows first; the dot is the worst of them."""
        worst = next((c for want in ("needs", "") for c in chips if c.state == want), chips[0] if chips else None)
        if worst is not None:
            self.platform, self.state = worst.platform, worst.state
        self.count = len(chips)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.platform:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _soft(p, self)
        _logo(p, self.platform, QRect(0, 0, 28, 30), True, self.state)
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(28, 0, 12, 30), Qt.AlignmentFlag.AlignCenter, str(self.count))
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()


class FixBar(QFrame):
    """One bar over the chat for a platform that signed you out, reached its daily limit or dropped. Gone once it's fixed."""

    pressed = Signal(str)  # the platform to sign in to

    def __init__(self):
        super().__init__()
        self.platform = ""
        self.setObjectName("chatFix")
        self.setStyleSheet(f"#chatFix {{ background: {theme.PANE_TITLE}; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        line = QHBoxLayout(self)
        line.setContentsMargins(12, 8, 12, 8)
        line.setSpacing(9)
        self.mark = QLabel()
        self.mark.setStyleSheet("background: transparent;")
        line.addWidget(self.mark)
        self.text = words("", 13, 800, theme.TEXT_BRIGHT)
        self.text.setWordWrap(True)
        line.addWidget(self.text, 1)
        self.press = button("Sign In", "good", 28)
        self.press.clicked.connect(lambda _=False: self.pressed.emit(self.platform))
        line.addWidget(self.press)
        self.hide()

    def say(self, platform: str, text: str, sign_in: bool = True) -> None:
        """text "" puts the bar away."""
        if (platform, text) == (self.platform, self.text.text()) and self.isHidden() != bool(text):
            return
        self.platform = platform
        self.text.setText(text)
        if text:
            self.mark.setPixmap(platform_logos.tile(platform, 18, ratio=self.devicePixelRatioF() or 2.0))
            self.press.setVisible(sign_in)
        self.setVisible(bool(text))


class Tags(QWidget):
    """Names or words as small pills with an x, then + Add, which becomes a box. parse: what was typed -> entries."""

    changed = Signal()

    def __init__(self, items: list[str], parse: Callable[[str], list[str]], hint: str):
        super().__init__()
        self.items, self._parse, self._hint = list(items), parse, hint
        self.box: QLineEdit | None = None
        self.setObjectName("tags")
        self.setStyleSheet(f"#tags {{ background: transparent; }} #tag {{ background: {theme.RAISED};"
                           f" border: 1px solid {theme.CARD_EDGE}; border-radius: 15px; }}")
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self._flow = FlowLayout(self, 8)
        self._fill()

    def _fill(self, typing: bool = False) -> None:
        while self._flow.count():
            old = self._flow.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.box = None
        for item in self.items:
            self._flow.addWidget(self._tag(item))
        if typing:
            self.box = QLineEdit()
            self.box.setPlaceholderText(self._hint)
            self.box.setFixedSize(170, 30)
            self.box.returnPressed.connect(lambda: self.take(again=True))
            self.box.editingFinished.connect(lambda: self.take())
            self._flow.addWidget(self.box)
            self.box.show()
            self.box.setFocus()
        else:
            self.add = link_button("+ " + tt("Add"))
            self.add.setFixedHeight(30)
            self.add.clicked.connect(lambda _=False: self._fill(typing=True))
            self._flow.addWidget(self.add)
            self.add.show()
        self.updateGeometry()

    def _tag(self, item: str) -> QFrame:
        tag = QFrame()
        tag.setObjectName("tag")
        tag.setFixedHeight(30)
        line = QHBoxLayout(tag)
        line.setContentsMargins(11, 0, 5, 0)
        line.setSpacing(4)
        name = words("", 13, 800, theme.TEXT_BRIGHT)
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setText(name.fontMetrics().elidedText(item, Qt.TextElideMode.ElideRight, 260))
        name.setToolTip(item)
        line.addWidget(name)
        cross = mini_x()
        cross.setFixedSize(20, 20)
        cross.setIconSize(QSize(11, 11))
        cross.setAutoDefault(False)
        cross.setCursor(Qt.CursorShape.PointingHandCursor)
        cross.setAccessibleName(tr("Remove {tag}", tag=item))
        cross.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; margin: 0px;"
                            " min-height: 20px; max-height: 20px; min-width: 20px; max-width: 20px; }")
        cross.clicked.connect(lambda _=False, i=item: self.drop(i))
        line.addWidget(cross)
        return tag

    def drop(self, item: str) -> None:
        self.items = [i for i in self.items if i != item]
        self._fill()
        self.changed.emit()

    def put(self, items) -> None:
        """Add the ones that aren't there yet."""
        new = [i for i in dict.fromkeys(items) if i not in self.items]
        self.items += new
        self._fill()
        if new:
            self.changed.emit()

    def take(self, again: bool = False) -> None:
        """What's in the box joins the list. again: Enter was pressed, so the box stays for the next one."""
        box, self.box = self.box, None
        if box is None:
            return
        typed = self._parse(box.text())
        new = [i for i in typed if i not in self.items]
        self.items += new
        self._fill(typing=again and bool(typed))
        if new:
            self.changed.emit()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, self._flow.heightForWidth(max(self.width(), 200)))


class HideFromChat(CardDialog):
    """Names and words that never show in chat, here or on your stream. Nothing is deleted on the platform. The same
    saved lists as before (chat/hidden.py, chat/word_filter.py)."""

    def __init__(self, hub, parent: QWidget | None = None):
        from sprigcast.app.live_stage import Switch
        from sprigcast.chat import hidden, word_filter

        super().__init__("Hide From Chat", parent, width=460)
        self.hub = hub
        self.flat_shell()
        mark = QLabel()
        mark.setPixmap(icons.pixmap("outline:eye", theme.TEXT, 20))
        mark.setStyleSheet("background: transparent;")
        self._head.layout().insertWidget(0, mark)
        self.body.setSpacing(12)

        self.names = Tags(hidden.load(), hidden.parse, tr("A name"))
        names = Card("Names")
        self._list(names, self.names)
        self.add_all = button("Add All")
        self.add_all.setAutoDefault(False)
        self.add_all.clicked.connect(lambda _=False: self.names.put(hidden.COMMON_BOTS))
        names.row("Common Bots", self.add_all, last=True)
        self.body.addWidget(names)
        self.names.changed.connect(self._bots)
        self._bots()

        self.words = Tags(list(hub.blocked_words), word_filter.parse, tr("A word (spam* for spammer)"))
        words_card = Card("Words")
        self._list(words_card, self.words)
        self.links = Switch()
        self.links.setChecked(hub.hide_links)
        self.links.setAccessibleName(tr("Lines With Links"))
        words_card.row("Lines With Links", self.links, last=True)
        self.body.addWidget(words_card)
        self.add_buttons("Save")

    def _list(self, card: Card, tags: Tags) -> None:
        holder = QFrame()
        holder.setObjectName("modRow")
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 12, 0, 12)
        box.addWidget(tags)
        card.body.addWidget(holder)

    def _bots(self) -> None:
        from sprigcast.chat import hidden

        self.add_all.setEnabled(not set(hidden.COMMON_BOTS) <= set(self.names.items))

    def accept(self) -> None:
        self.names.take()
        self.words.take()
        self.hub.set_hidden(self.names.items)
        self.hub.set_word_filter(self.words.items, self.links.isChecked(), save=True)
        super().accept()


class ChatNames(CardDialog):
    """Chats read by their channel's name, without signing in. An empty box: that platform isn't read by name."""

    def __init__(self, panel, parent: QWidget | None = None):
        from sprigcast.app.card import FIELD_STYLE
        from sprigcast.app.chat_panel import HINTS, PLATFORMS, saved_names

        super().__init__("Chat Names", parent, width=460)
        self.panel = panel
        self.flat_shell()
        self.body.setSpacing(12)
        names, mine = saved_names(), panel._account()
        self.fields: dict[str, QLineEdit] = {}
        for platform, (title, _colour) in PLATFORMS.items():
            if platform == "tiktok":
                continue  # no name to type: Tools > TikFinity turns it on
            line = QHBoxLayout()
            line.setSpacing(12)
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(platform, 28))
            mark.setFixedSize(28, 28)
            mark.setStyleSheet("background: transparent;")
            line.addWidget(mark)
            if platform == "twitch" and mine and not names.get("twitch"):  # your own chat: nothing to type
                line.addWidget(words(mine, 14, 700, theme.LABEL), 1)
                line.addWidget(words(tt("Signed In"), 13, 700, theme.LABEL))
                self.body.addLayout(line)
                continue
            field = self.fields[platform] = QLineEdit(names.get(platform, ""))
            field.setStyleSheet(FIELD_STYLE)
            field.setMinimumHeight(34)
            field.setAccessibleName(title)
            field.setPlaceholderText(tr(HINTS[platform]))
            line.addWidget(field, 1)
            self.body.addLayout(line)
        self.told = words("", 13, 700, theme.WARN)
        self.told.hide()
        self.body.addWidget(self.told)
        self.add_buttons("Save")

    def accept(self) -> None:
        from sprigcast.app.chat_panel import name_for

        names = {}
        for platform, field in self.fields.items():
            text = field.text().strip()
            if not text:
                continue
            name = name_for(platform, text)
            if name is None:
                field.setFocus()
                field.selectAll()
                self.told.setText(tr("That doesn't look like a channel name"))
                self.told.show()
                return
            names[platform] = name
        self.panel.use_names(names)
        super().accept()
