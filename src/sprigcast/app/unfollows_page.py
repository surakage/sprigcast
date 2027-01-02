"""Chat Bot > Unfollows (Twitch only; user asked 2026-12-17): who stopped following your Twitch channel, and when.

The list is read by sprigcast.chat_unfollows on a worker (a minute after start, then every 30 minutes); this page
only reads what it kept, so it's cheap to refresh. Private: it lives in this window and is never drawn on stream.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import platform_logos, theme
from sprigcast.core.lang import tr, tt

REFRESH_MS = 2000  # while the tab is shown: picks up a Check Now or the 30-minute look as it lands


def ago(epoch: float, now: float | None = None) -> str:
    """'just now', '5 min ago', '3 h ago', 'yesterday', '4 days ago'."""
    seconds = max(0, int((now or time.time()) - epoch))
    if seconds < 60:
        return tr("just now")
    if seconds < 3600:
        return tr("{n} min ago", n=seconds // 60)
    if seconds < 86400:
        return tr("{n} h ago", n=seconds // 3600)
    days = seconds // 86400
    return tr("yesterday") if days == 1 else tr("{n} days ago", n=days)


def _back(data: dict | None = None):
    from sprigcast import chat_unfollows

    return chat_unfollows


class UnfollowsPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        from sprigcast.app.card import section
        from sprigcast.app.chat_bot_window import NAME_CSS, QUIET, SMALL_PILL, _remove_pill, _scroller
        from sprigcast.app.rewards_window import _switch_row

        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._quiet, self._name_css, self._remove_pill = QUIET, NAME_CSS, _remove_pill
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        # Left: the list
        frame, box = section("", 10)
        top = QHBoxLayout()
        top.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(platform_logos.tile("twitch", 22))
        mark.setToolTip(tr("Twitch only"))
        top.addWidget(mark)
        title = QLabel(tt("Unfollows"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        self.clear_all = _remove_pill("Clear All", small=True)
        self.clear_all.setToolTip(tr("Clear every line from this list"))
        self.clear_all.clicked.connect(lambda: self._forget(None))
        top.addWidget(self.clear_all)
        box.addLayout(top)
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; background: transparent;")
        self.problem.hide()
        box.addWidget(self.problem)
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(self.empty)
        inner = QWidget()
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.rows.addStretch(1)
        box.addWidget(_scroller(inner), 1)
        row.addWidget(frame, 6)

        # Right: tracking
        side = QVBoxLayout()
        side.setSpacing(16)
        frame, box = section(tt("Tracking"), 8)
        self.track = _switch_row(box, "Track Unfollows", "Twitch only. Off until you turn it on.")
        self.track.toggled.connect(self._set_on)
        about = QLabel(tr("Twitch doesn't say when someone unfollows, so SprigCast compares your follower list "
                          "every 30 minutes while it's open. The first look only notes who follows you."))
        about.setWordWrap(True)
        about.setStyleSheet(QUIET)
        box.addWidget(about)
        box.addSpacing(4)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        box.addWidget(self.status)
        check = QHBoxLayout()
        # a plain pill, as Turn Off Unused: looking again is no Save, Apply or Cancel
        self.check_now = QPushButton(tt("Check Now"))
        self.check_now.setStyleSheet(theme.button_style(16, "6px 20px") + SMALL_PILL)
        self.check_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_now.setAutoDefault(False)
        self.check_now.setToolTip(tr("Read your follower list again now"))
        self.check_now.clicked.connect(self._check_now)
        check.addWidget(self.check_now)
        check.addStretch(1)
        box.addLayout(check)
        side.addWidget(frame)
        frame, box = section(tt("Private"), 8)
        private = QLabel(tr("Only you see this list. It's never said in chat and never shown on stream."))
        private.setWordWrap(True)
        private.setStyleSheet(QUIET)
        box.addWidget(private)
        side.addWidget(frame)
        side.addStretch(1)
        row.addLayout(side, 5)

        self._shown: tuple | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.fill)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.fill()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    # ---------------------------------------------------------------------------------------------------------

    def fill(self) -> None:
        back = _back()
        data = back.unfollows()
        busy = bool(getattr(back.RUN, "busy", False))
        on = bool(data.get("on"))
        self.track.blockSignals(True)
        self.track.setChecked(on)
        self.track.blockSignals(False)
        checked, followers = int(data.get("checked") or 0), int(data.get("followers") or 0)
        if not on:
            status = tr("Off")
        elif busy:
            status = tr("Checking…")
        elif not checked:
            status = tr("First look in about a minute")
        else:
            status = tr("Last checked {when} · {n} followers", when=ago(checked), n=f"{followers:,}")
        self.status.setText(status)
        self.check_now.setEnabled(on and not busy)
        problem = str(data.get("problem") or "")
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        lines = list(data.get("unfollows") or [])
        key = (tuple((u.get("id"), u.get("left"), u.get("back")) for u in lines), int(time.time() // 60))
        self.clear_all.setVisible(bool(lines))
        if not lines:
            self.empty.setText(tr("Turn on Track Unfollows to start.") if not on else
                               tr("No unfollows yet. The first look only notes who follows you.") if not checked else
                               tr("No one has unfollowed since tracking started."))
        self.empty.setVisible(not lines)
        if key == self._shown:
            return
        self._shown = key
        while self.rows.count() > 1:
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for i, line in enumerate(lines):
            self.rows.insertWidget(i, self._row(line))

    def _row(self, line: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("unfollowRow")
        card.setStyleSheet(f"#unfollowRow {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 10px; }")
        card.setFixedHeight(42)
        row = QHBoxLayout(card)
        row.setContentsMargins(12, 0, 8, 0)
        row.setSpacing(10)
        name = QLabel(str(line.get("name") or ""))
        name.setStyleSheet(self._name_css)
        name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(name, 1)
        when = QLabel(tr("left {when}", when=ago(float(line.get("left") or 0))))
        when.setStyleSheet(self._quiet)
        when.setToolTip(time.strftime("%Y-%m-%d %H:%M", time.localtime(float(line.get("left") or 0))))
        row.addWidget(when)
        if line.get("back"):
            tag = QLabel(tr("CAME BACK"))
            tag.setStyleSheet(f"color: {theme.ACCENT}; background: {theme.CHROME}; border: 1px solid {theme.ACCENT};"
                              " border-radius: 9px; padding: 1px 8px; font-size: 11px; font-weight: 900;"
                              " letter-spacing: 1px;")
            tag.setFixedHeight(22)
            tag.setToolTip(tr("Followed again {when}", when=ago(float(line["back"]))))
            row.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)
        clear = QPushButton()  # the small × the Timed Actions rows use: a red pill on every line was too loud
        theme.make_cross(clear, 26)
        clear.setAutoDefault(False)
        clear.setAccessibleName(tr("Clear"))
        clear.setToolTip(tr("Clear this line"))
        clear.clicked.connect(lambda _=False, uid=line.get("id"): self._forget(uid))
        row.addWidget(clear)
        return card

    def _set_on(self, on: bool) -> None:
        _back().set_on(on)
        self.fill()

    def _check_now(self) -> None:
        _back().check_now()
        self.status.setText(tr("Checking…"))

    def _forget(self, user_id) -> None:
        if user_id is None:
            from PySide6.QtWidgets import QMessageBox

            from sprigcast.app import message as msgbox

            if msgbox.question(self, tr("Clear All"), tr("Clear every line from the Unfollows list?"), go=tt("Clear All")) \
                    != QMessageBox.StandardButton.Yes:
                return
        _back().forget(user_id)
        self._shown = None
        self.fill()
