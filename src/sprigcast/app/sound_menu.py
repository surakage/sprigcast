"""The two rows of a sound's right-click menu that aren't plain entries (Petal's 0.7 mockup, user OK 2026-12-22): its mute
and Monitor Off | On | Only along the top, and a line with a switch. Both leave the menu open, so a sound can be muted
and heard in one visit. The menu itself is main_window._fill_sound_menu, the same on Build's strips and Live's card."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QWidget, QWidgetAction

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt


def _row(menu: QMenu, widget: QWidget) -> QWidgetAction:
    action = QWidgetAction(menu)
    action.setDefaultWidget(widget)
    menu.addAction(action)
    return action


def add_top(menu: QMenu, sound, change: Callable[[dict], None]) -> QWidgetAction:
    """The pearl mute and Monitor Off | On | Only, for a sound_card.Sound."""
    from sprigcast.app.audio_page import _mute_button
    from sprigcast.app.segmented import Segmented
    from sprigcast.app.sound_pop import monitor_pick

    row = QWidget(menu)
    row.setObjectName("soundTop")
    row.setStyleSheet("#soundTop { background: transparent; }")
    line = QHBoxLayout(row)
    line.setContentsMargins(7, 5, 9, 5)
    line.setSpacing(12)
    mute = _mute_button(sound.muted)

    def muted(on: bool) -> None:
        mute.setToolTip(tr("Unmute") if on else tr("Mute"))
        mute.setAccessibleName(mute.toolTip())

    muted(sound.muted)
    mute.toggled.connect(muted)
    mute.clicked.connect(lambda on: change({"muted": on}))
    line.addWidget(mute)
    line.addStretch(1)
    word = QLabel(tt("Monitor"))
    word.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    line.addWidget(word)
    pick = Segmented([(False, "Off"), (True, "On"), ("only", "Only")],
                     "only" if sound.monitor == "only" else bool(sound.monitor))
    pick.setStyleSheet(monitor_pick())
    pick.setAccessibleName(tr("Monitor"))
    why = (tr("Set in App Split's {channel} channel", channel=sound.split) if sound.split else
           "" if sound.can_monitor else tr("Desktop sound already plays on your speakers, so Monitor stays off."))
    for value, tip in ((False, "On the stream and recordings, not your headphones"),
                       (True, "On the stream and in your headphones"),
                       ("only", "Only your headphones: never on the stream")):
        pick.buttons[value].setToolTip(why or tr(tip))
        pick.buttons[value].setEnabled(not why)
    pick.picked.connect(lambda value: change({"monitor": value}))
    line.addWidget(pick)
    row.mute, row.monitor = mute, pick
    return _row(menu, row)


class _SwitchLine(QWidget):
    """An icon, a few words and a switch, laid out as the menu's own rows; a click anywhere turns the switch."""

    def __init__(self, menu: QMenu, icon: str, words: str, on: bool):
        from sprigcast.app.live_stage import Switch

        super().__init__(menu)
        self.setObjectName("switchLine")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("#switchLine { background: transparent; border-radius: 0px; }"
                           f"#switchLine:hover {{ background: {theme.RAISED}; }}"
                           f"#switchLine QLabel {{ background: transparent; color: {theme.TEXT}; font-weight: 700; }}")
        line = QHBoxLayout(self)
        line.setContentsMargins(11, 4, 12, 4)  # its icon and words under the plain rows' own
        line.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(icons.pixmap(icon, theme.TEXT, 16))
        mark.setFixedWidth(16)
        line.addWidget(mark)
        line.addWidget(QLabel(words), 1)
        line.addSpacing(14)
        self.switch = Switch()
        self.switch.setAccessibleName(words)
        self.switch.setChecked(on)
        line.addWidget(self.switch)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        event.accept()  # (never the menu's: it would close)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.switch.click()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        event.accept()


def add_switch(menu: QMenu, icon: str, words: str, on: bool, changed: Callable[[bool], None], tip: str = "") -> QWidgetAction:
    line = _SwitchLine(menu, icon, words, on)
    line.setToolTip(tip)
    line.switch.toggled.connect(changed)
    action = _row(menu, line)
    action.setText(words)  # what a screen reader hears, and Enter on the row
    action.triggered.connect(lambda _=False: line.switch.click())
    return action
