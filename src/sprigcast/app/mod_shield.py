"""The Chat panel's shield button and its card (Petal pc-08 mod-shield-*, MODERATION-SPEC "Shield button").

ShieldButton replaces the old "Mod" pill: a shield, the protection level's word and Home's amber count. Four looks:
badge (something waits on you), quiet (nothing waits), open (its card shows) and off (Protection is off).

ShieldCard opens beside chat, never over it: Protection's switch, Level, Needs You (rows stacked, scrolling inside
on a short screen), Quick Modes and Open Moderation. It's Moderation › Home's own pieces in a narrow card."""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from sprigcast.app import icons, theme
from sprigcast.app import moderation_pages as mp
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

CARD_W = 380
GAP = 8  # between the card and the chat panel
NEEDS_MOST = 3  # rows shown before Needs You scrolls (fewer on a short screen)


def level_word() -> str:
    """The pill's word: the level's name, or Off while Protection is off."""
    try:
        s = mp.automod().get()
    except Exception:  # noqa: BLE001
        return tt("Off||state")
    if not s.get("on"):
        return tt("Off||state")
    return tt(dict(mp.LEVELS).get(str(s.get("level") or ""), "Custom"))


class ShieldButton(QPushButton):
    """In place of the old Mod pill: shield, level word, amber count."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr("Moderation"))
        self.setToolTip(tr("Moderation: your protection level, what waits on you and Twitch's chat modes"))
        self.setObjectName("shieldPill")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(6)
        self.mark = QLabel()
        self.word = QLabel()
        self.count = mp.badge(0)
        for w in (self.mark, self.word, self.count):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lay.addWidget(w)
        self.setFixedHeight(28)
        self.toggled.connect(lambda _on: self.show_state())
        self.show_state()

    _short = False

    def set_short(self, short: bool) -> None:
        """Just the shield, without its word: a narrow chat panel with many logos."""
        if short != self._short:
            self._short = short
            self.show_state()

    def full_width(self) -> int:
        """How wide it is with its word."""
        count = self.count.sizeHint().width() + 6 if not self.count.isHidden() else 0
        return 10 + 16 + 6 + self.word.sizeHint().width() + count + (6 if count else 12)

    def show_state(self, waiting: int | None = None) -> None:
        if waiting is None:
            waiting = mp.needs_count()
        word = level_word()
        off = word == tt("Off||state")
        picked = self.isChecked()
        # (Petal) plain while closed, the picked fill only while its card is open; Off is muted
        ink = theme.PICK_TEXT if picked else (theme.MUTED if off else theme.TEXT)
        self.setStyleSheet(
            # (user 2026-12-29 "smaller icons ... remove the buttons") the plain line shield and its word
            "QPushButton#shieldPill { background: transparent; border: 1px solid transparent; border-radius: 14px;"
            " padding: 0px; min-height: 26px; max-height: 26px; }"
            "QPushButton#shieldPill:hover { background: rgba(128, 128, 128, 46); }"
            "QPushButton#shieldPill:pressed { background: rgba(128, 128, 128, 90); }"
            + theme.pick_checked("QPushButton#shieldPill"))
        self.mark.setPixmap(icons.pixmap("outline:shield", ink, 16))
        self.mark.setFixedSize(16, 16)
        self.mark.setStyleSheet("background: transparent;")
        self.word.setText(word)
        self.word.setStyleSheet(f"color: {ink}; font-size: 13px;"
                                " font-weight: 800; background: transparent;")
        self.count.setText(str(waiting))
        self.count.setVisible(bool(waiting))
        self.word.setVisible(not self._short)
        self.layout().setContentsMargins(10, 0, 6 if waiting else 10 if self._short else 12, 0)
        self.setAccessibleDescription(tr("{count} waiting", count=waiting) if waiting else "")
        self.setMinimumWidth(self.layout().sizeHint().width())


class ShieldCard(mp.HomePage):
    """Moderation › Home's switch, Level, Needs You and Quick Modes in one narrow card beside chat."""

    closed = Signal()

    def __init__(self, open_moderation: Callable[[], None], clear_chat: Callable[[], None] | None = None,
                 channel: Callable[[], str] | None = None, parent: QWidget | None = None):
        # (not HomePage's own build: only the pieces this card shows, in its own order)
        mp.ModPage.__init__(self, "Moderation", parent=parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._run = mp._thread_run
        self._open_page = lambda _key: None
        self._channel = channel  # the chat panel's own Twitch chat, when it has one
        self.setStyleSheet(self.styleSheet() + f"#modPage {{ background: {theme.PANE_FILL};"
                                               f" border: 1px solid {theme.EDGE_STRONG}; border-radius: 12px; }}"
                                               "#modHead { background: transparent; border-top-left-radius: 12px;"
                                               " border-top-right-radius: 12px; }")
        self.setFixedWidth(CARD_W)
        head_lay = self.head
        mark = QLabel()
        mark.setPixmap(icons.pixmap("outline:shield", theme.TEXT_BRIGHT, 18))
        mark.setFixedSize(18, 18)
        mark.setStyleSheet("background: transparent;")
        head_lay.insertWidget(0, mark)
        title = head_lay.itemAt(1).widget()
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 16px; font-weight: 800; background: transparent;")
        self.well.setContentsMargins(0, 0, 0, 0)
        self.well.setSpacing(0)

        from sprigcast.app.live_stage import Switch
        from sprigcast.app.segmented import Segmented

        s = mp.automod().get()
        self.on = Switch()
        self.on.setChecked(bool(s.get("on")))
        self.on.setAccessibleName(tr("Protection"))
        self.on.toggled.connect(lambda on: (self._keep(on=bool(on)), self.changed.emit()))
        head_lay.addWidget(self.on)
        level = str(s.get("level") or "custom")
        self.level = Segmented([(k, tt(w)) for k, w in mp.LEVELS] + [("custom", tt("Custom"))], level)
        self.level.buttons["custom"].setVisible(level == "custom")
        self.level.buttons["custom"].setEnabled(False)
        self.level.picked.connect(lambda lv: (self._level_picked(lv), self.changed.emit()))
        self.well.addWidget(self._section("Level", self.level))

        needs = QWidget()
        needs.setStyleSheet("background: transparent;")
        needs_box = QVBoxLayout(needs)
        needs_box.setContentsMargins(0, 0, 0, 0)
        needs_box.setSpacing(0)
        self.needs_badge = mp.badge(0)
        needs_box.addWidget(self._section("Needs You", self.needs_badge))
        self.needs_list = QWidget()
        self.needs_list.setStyleSheet("background: transparent;")
        self.needs_box = QVBoxLayout(self.needs_list)
        self.needs_box.setContentsMargins(0, 0, 0, 0)
        self.needs_box.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidget(self.needs_list)
        self.needs_scroll = scroll
        needs_box.addWidget(scroll)
        self.needs = needs
        self.well.addWidget(needs)

        mark_t = mp.logo("twitch", 20)
        mark_t.setToolTip(tr("Twitch only"))
        from sprigcast.app import shown_places

        modes = QWidget()  # (Twitch's own modes)
        modes.setStyleSheet("background: transparent;")
        modes_box = QVBoxLayout(modes)
        modes_box.setContentsMargins(0, 0, 0, 0)
        modes_box.setSpacing(0)
        modes_box.addWidget(self._section("Quick Modes", mark_t, line_below=False))
        modes.setHidden("twitch" in shown_places.hidden())
        self.modes = modes
        self.well.addWidget(modes)
        grid = QGridLayout()
        grid.setContentsMargins(18, 4, 18, 14)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.mode_buttons: dict[str, QPushButton] = {}
        for i, (key, name, tip) in enumerate(mp.MODES):
            b = QPushButton(tt(name))
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tr(tip))
            b.setStyleSheet(theme.button_style(18, "0px 6px")
                            + "QPushButton { font-size: 12px; font-weight: 800; min-height: 36px; max-height: 36px;"
                              " padding: 0px 8px; }"
                              f"QPushButton:checked {{ background: {theme.lit_fill(mp.AMBER)}; color: {mp.AMBER_TEXT};"
                              f" border-color: {theme.mix(mp.AMBER, '#000000', 0.3)}; }}")
            b.setFixedHeight(38)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda on, k=key: self._mode_clicked(k, on))
            grid.addWidget(b, i // 3, i % 3)
            self.mode_buttons[key] = b
        modes_box.addLayout(grid)
        said = self._mode_said_row()
        said.layout().setContentsMargins(18, 0, 18, 12)
        modes_box.addWidget(said)

        foot = QFrame()
        foot.setObjectName("shieldFoot")
        foot.setStyleSheet(f"#shieldFoot {{ background: transparent; border: none;"
                           f" border-top: 1px solid {theme.PANE_LINE}; }}")
        foot_lay = QHBoxLayout(foot)
        foot_lay.setContentsMargins(18, 10, 18, 12)
        self.clear_button = None
        if clear_chat is not None:  # (the old mod bar's Clear: it asks "Sure?" once)
            self.clear_button = mp.button("Clear Chat", "plain", 32)
            self.clear_button.setToolTip(tr("Remove every message in your Twitch chat"))
            self._clear_chat = clear_chat
            self._sure = QTimer(self, singleShot=True, interval=3000)
            self._sure.timeout.connect(lambda: self._clear_face(False))
            self.clear_button.clicked.connect(self._clear_pressed)
            foot_lay.addWidget(self.clear_button)
        foot_lay.addStretch(1)
        go = mp.button("Open Moderation", "plain", 32)
        go.clicked.connect(lambda: (self.close(), open_moderation()))
        foot_lay.addWidget(go)
        self.well.addWidget(foot)

        self._modes_read.connect(self._show_modes)
        self._mode_answer.connect(self._mode_answered)
        self._done.connect(self._said)
        self._needs_moved.connect(self.refresh)
        self._listening = False
        self._noting = False
        self._tick = QTimer(self, interval=5000)
        self._tick.timeout.connect(self.refresh)

    def _clear_pressed(self) -> None:
        if not self._sure.isActive():
            self._clear_face(True)
            self._sure.start()
            return
        self._sure.stop()
        self._clear_face(False)
        self._clear_chat()

    def _clear_face(self, sure: bool) -> None:
        """(Petal) Clear Chat, or a red "Sure?" while it waits for the second press."""
        b = mp.button("Sure?" if sure else "Clear Chat", "bad" if sure else "plain", 32)
        self.clear_button.setStyleSheet(b.styleSheet())
        self.clear_button.setText(b.text())
        b.deleteLater()

    def _twitch_channel(self) -> str:
        return (self._channel() if self._channel is not None else "") or mp.own_twitch()

    def _section(self, title: str, *right: QWidget, line_below: bool = True) -> QFrame:
        bar = QFrame()
        bar.setObjectName("shieldRow")
        bar.setStyleSheet(f"#shieldRow {{ background: transparent; border: none;"
                          f" border-bottom: 1px solid {theme.PANE_LINE if line_below else 'transparent'}; }}")
        bar.setFixedHeight(50)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(18, 0, 18, 0)
        lay.setSpacing(8)
        lay.addWidget(mp.words(tt(title), 14, 800, theme.TEXT_BRIGHT))
        if title == "Level":
            lay.addStretch(1)
        for w in right:
            lay.addWidget(w)
        if title != "Level":
            lay.addStretch(1)
        return bar

    # Needs You: rows stacked (who and what over the words, buttons under) -----------------------------------

    def _need_row(self, item: dict[str, Any], last: bool) -> QFrame:
        what, (main, kind), other = mp.NEEDS[item["kind"]]
        line = QFrame()
        line.setObjectName("shieldNeed")
        line.setStyleSheet(f"#shieldNeed {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        box = QVBoxLayout(line)
        box.setContentsMargins(18, 10, 18, 12)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        if item["kind"] == "golive":
            clock = QLabel()
            clock.setPixmap(icons.icon("clock", theme.TEXT, 20).pixmap(20, 20))
            clock.setFixedSize(20, 20)
            clock.setStyleSheet("background: transparent;")
            top.addWidget(clock)
        else:
            top.addWidget(mp.logo(item["platform"], 20))
        who = mp.words(item["user"], 14, 800, theme.TEXT_BRIGHT)
        top.addWidget(who, 1)
        if what:
            top.addWidget(mp.words(tt(what), 13, 600, theme.MUTED))
        box.addLayout(top)
        said = mp.words(item["text"], 13, 600, theme.TEXT)
        said.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        said.setToolTip(item["text"])
        box.addWidget(said)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        for text, look, yes in ((main, kind, True), (other, "plain", False)):
            b = mp.button(text, look, 30)
            b.clicked.connect(lambda _=False, i=item, y=yes: self._answer(i, y))
            buttons.addWidget(b)
        buttons.addStretch(1)
        box.addLayout(buttons)
        line.setFixedHeight(NEED_ROW_H)
        return line

    def _fill_needs(self, rows: list[dict[str, Any]]) -> None:
        while self.needs_box.count():
            item = self.needs_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for i, item in enumerate(rows):
            self.needs_box.addWidget(self._need_row(item, last=i == len(rows) - 1))
        self._needs_rows = len(rows)
        self.needs_badge.setText(str(len(rows)))
        self.needs_badge.setVisible(bool(rows))
        self.needs.setVisible(bool(rows))
        self._fit_needs()

    def _fit_needs(self) -> None:
        """(Petal) on a short screen Needs You scrolls inside the card: the card never runs off the screen."""
        rows = getattr(self, "_needs_rows", 0)
        screen = self.screen().availableGeometry().height() if self.screen() is not None else 900
        others = 52 + 50 + 50 + 50 + 2 * 42 + 18 + 56 + 2 * GAP  # head, Level, Needs You, Quick Modes, foot
        fit = max(1, min(NEEDS_MOST, (screen - others) // NEED_ROW_H))
        self.needs_scroll.setFixedHeight(min(rows, fit) * NEED_ROW_H)
        self.adjustSize()

    def refresh(self) -> None:
        self._fill_needs(mp.needs_rows())
        self.changed.emit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        """(Petal) a rounded card: the window itself is cut to the 12 px corners its sheet draws."""
        from PySide6.QtGui import QPainterPath, QRegion

        QWidget.resizeEvent(self, event)
        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(), 12, 12)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def place_beside(self, panel: QWidget) -> None:
        """To the left of the chat panel, its top at the chat's top; on the screen."""
        self.refresh()  # (showEvent reads again; this sizes the card before it's placed)
        spot = panel.mapToGlobal(QPoint(-self.width() - GAP, 0))
        area = panel.screen().availableGeometry() if panel.screen() is not None else None
        if area is not None:
            spot.setX(max(area.left() + GAP, spot.x()))
            spot.setY(max(area.top() + GAP, min(spot.y(), area.bottom() - self.height() - GAP)))
        self.move(spot)
        self.show()

    def hideEvent(self, event) -> None:  # noqa: N802
        import time

        super().hideEvent(event)
        self.closed_at = time.monotonic()
        self.closed.emit()

    closed_at = 0.0


NEED_ROW_H = 112

