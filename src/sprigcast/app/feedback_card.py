"""Help → Send feedback (V1, user 2026-12-04 "make it unique to us"): "Help SprigCast Grow".

    Help SprigCast Grow                                    (×)
    (sloth)  Love a new idea! Tell us what would make SprigCast better.
    ╭ What's On Your Mind? ─────────────────────────────────╮
    │ [Something Broke]   [An Idea]   [A Question]          │   big tiles, the picked one silver
    ╰───────────────────────────────────────────────────────╯
    ╭ Tell Us ─────────────╮  a title and what happened (needed)
    ╭ Show Us ─────────────╮  drop pictures (up to 10) · Screenshot · Record
    ╭ We'll Add For You ───╮  chips: log, system, version, cameras · See What's Sent
    [            Send to SlothBloom            ]

The sloth and its line follow the picked kind. Sending, the pictures and the clip are problem_report's
(send_report, grab_screenshot, start_clip, auto_summary); the crash card after a crash stays problem_report.ask.
"""

from __future__ import annotations

import logging
import tempfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, problem_report, theme
from sprigcast.app.card import CardDialog, section
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

MAX_PICTURES = 10
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
SHOT_HUE = "#8f5e3c"  # Screenshot's own cocoa (colour sheet)
REC_INK = "#e0303e"
# kind: (tile words, pack glyph, tile colour, sloth picture, its line)
KINDS = {
    "bug": ("Something Broke", "bug", "rose", "trouble",
            "Something broke? Tell us what happened and we'll fix it."),
    "idea": ("An Idea", "bulb", "yellow", "happy", "Love a new idea! Tell us what would make SprigCast better."),
    "question": ("A Question", "info", "blue", "welcome",
                 "Ask away. A real person on the SlothBloom team reads every note."),
}
CHIP_MARKS = ("🌿", "🖥", "🌱", "🎥")  # log, system, version, cameras
# My Reports' status chips: each status its own colour (theme attribute names, read when drawn)
BUBBLE_TEXT_MAX = 300  # a message bubble's words at most this wide
STATUS_HUES = {"sent": "MUTED", "in review": "WARN", "answered": "INFO", "fixed": "ACCENT"}


def has_reports() -> bool:
    """My Reports shows once problem_report can list what this install sent (Root's backend)."""
    return all(hasattr(problem_report, name) for name in ("my_reports", "report_thread", "reply"))


def status_word(status) -> str:
    return str(status or "sent").replace("_", " ").replace("-", " ").strip().lower()


def when(value) -> str:
    """'Today, 9:12 AM', 'Dec 2' or 'Nov 28, 2025' from an ISO time (or a datetime); anything else as it is."""
    try:
        at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return str(value or "")
    if at.tzinfo is not None:
        at = at.astimezone().replace(tzinfo=None)
    now = datetime.now()
    clock = at.strftime("%I:%M %p").lstrip("0")
    if at.date() == now.date():
        return tr("Today, {time}", time=clock)
    if at.year == now.year:
        return f"{at:%b} {at.day}"
    return f"{at:%b} {at.day}, {at.year}"


def _status_chip(status) -> QLabel:
    word = status_word(status)
    hue = getattr(theme, STATUS_HUES.get(word, "MUTED"))
    chip = QLabel(tt(word.title()))
    chip.setObjectName("fbStatus")
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    chip.setStyleSheet(f"#fbStatus {{ color: {hue}; border: 1.5px solid {hue}; border-radius: 10px;"
                       " padding: 2px 9px; font-size: 11px; font-weight: 800; background: transparent; }")
    return chip


def _sloth(art: str, height: int, ratio: float) -> QLabel:
    from sprigcast.app import empty

    label = QLabel()
    label.setStyleSheet("background: transparent;")
    picture = QPixmap(str(empty._file(art)))
    if not picture.isNull():
        picture = picture.scaledToHeight(round(height * ratio), Qt.TransformationMode.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        label.setPixmap(picture)
    return label


def _tile_style() -> str:
    return (f"QToolButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE}; border-radius: 16px;"
            f" padding: 8px 6px; color: {theme.TEXT}; font-weight: 800; }}"
            f"QToolButton:hover {{ border-color: {theme.EDGE_STRONG}; }}"
            + theme.pick_checked("QToolButton"))


def _chip_style() -> str:
    return (f"QLabel {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 11px;"
            f" padding: 3px 10px; color: {theme.TEXT}; font-size: 12px; font-weight: 600; }}")


class _Drop(QFrame):
    """The dashed box pictures are dropped on (or clicked to pick them)."""

    def __init__(self, card: FeedbackCard):
        super().__init__()
        self.card = card
        self.setObjectName("fbDrop")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_hot(False)
        from sprigcast.app import a11y

        a11y.clickable(self, tr("Add Pictures"), card.pick_pictures)

    def set_hot(self, hot: bool) -> None:
        edge = theme.ACCENT if hot else theme.EDGE_STRONG
        self.setStyleSheet(f"#fbDrop {{ background: {theme.FIELD}; border: 1.5px dashed {edge};"
                           " border-radius: 14px; }")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.card.pick_pictures()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(Path(u.toLocalFile()).suffix.lower() in PICTURE_TYPES for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self.set_hot(True)

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self.set_hot(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.set_hot(False)
        self.card.add_pictures([Path(u.toLocalFile()) for u in event.mimeData().urls()])
        event.acceptProposedAction()


class _Row(QFrame):
    """One report in My Reports: the whole row opens it."""

    def __init__(self, opened):
        super().__init__()
        self.opened = opened
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.opened()


class FeedbackCard(CardDialog):
    fetched = Signal(str, object)  # (what: "list" / "thread" / "reply", the answer or an Exception), from a worker

    def __init__(self, window, kind: str = "bug"):
        super().__init__("Help SprigCast Grow", window, width=520)
        self.window_ = window
        self.pictures: list[Path] = []
        self.clip: Path | None = None
        self.recording = None
        self.sent = None
        self.reports: list[dict] | None = None
        self.open_id = None
        self.add_close()
        self.fetched.connect(self._fetched)
        # Send Feedback | My Reports (the silver pick), once there's a backend to list them
        self.tabs = QFrame()
        self.tabs.setObjectName("segmented")
        from sprigcast.app.segmented import segmented_style

        self.tabs.setStyleSheet(segmented_style() + theme.pick_checked("QFrame#segmented QPushButton"))
        tab_row = QHBoxLayout(self.tabs)
        tab_row.setContentsMargins(3, 3, 3, 3)
        tab_row.setSpacing(2)
        self.tab_group = QButtonGroup(self)
        self.send_tab = QPushButton(tt("Send Feedback"))
        self.reports_tab = QPushButton(tt("My Reports"))
        for tab in (self.send_tab, self.reports_tab):
            tab.setCheckable(True)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.tab_group.addButton(tab)
            tab_row.addWidget(tab)
        self.send_tab.setChecked(True)
        self.send_tab.clicked.connect(lambda: self.show_page("send"))
        self.reports_tab.clicked.connect(lambda: self.show_page("reports"))
        self.body.addWidget(self.tabs)
        self.tabs.setVisible(has_reports())
        self.send_page = QWidget()
        self.send_page.setStyleSheet("background: transparent;")
        page = QVBoxLayout(self.send_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(14)
        self.body.addWidget(self.send_page)

        def card(title: str, spacing: int) -> QVBoxLayout:
            frame, box = section(tr(title), spacing)
            page.addWidget(frame)
            return box
        # The sloth and a friendly line, both following the picked kind
        hello = QHBoxLayout()
        hello.setSpacing(14)
        self.sloth = QLabel()
        self.sloth.setStyleSheet("background: transparent;")
        self.sloth.setFixedWidth(64)
        hello.addWidget(self.sloth)
        self.hello = QLabel()
        self.hello.setWordWrap(True)
        self.hello.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; background: transparent;")
        hello.addWidget(self.hello, 1)
        page.addLayout(hello)
        # What's on your mind: three tiles
        box = card("What's On Your Mind?", 8)
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self.kinds = QButtonGroup(self)
        self.tiles: dict[str, QToolButton] = {}
        for key, (words, glyph, hue, _art, _line) in KINDS.items():
            tile = QToolButton()
            tile.setText(tt(words))
            tile.setCheckable(True)
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setIcon(icons.press_tile_icon(glyph, hue, 34))
            tile.setIconSize(QSize(34, 34))
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile.setFixedHeight(78)
            tile.setStyleSheet(_tile_style())
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.clicked.connect(lambda _on=False, k=key: self.set_kind(k))
            self.kinds.addButton(tile)
            self.tiles[key] = tile
            tiles.addWidget(tile, 1)
        box.addLayout(tiles)
        # Tell us
        tell = card("Tell Us", 8)
        self.title_box = QLineEdit()
        self.title_box.setMaxLength(problem_report.TITLE_MAX)
        self.title_box.setPlaceholderText(tr("A few words, like “Camera goes black”"))
        tell.addWidget(self.title_box)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText(tr("What happened, and what did you expect? (needed)"))
        self.note.setFixedHeight(76)
        self.note.textChanged.connect(self._ready)
        tell.addWidget(self.note)
        # Show us: pictures, Screenshot, Record
        show = card("Show Us", 8)
        self.drop = _Drop(self)
        row = QHBoxLayout(self.drop)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(10)
        plus = QLabel()
        plus.setPixmap(icons.tile_icon("add", theme.TOOL_TILES["add"], 28).pixmap(28, 28))
        plus.setStyleSheet("background: transparent;")
        row.addWidget(plus)
        self.drop_words = QLabel()
        self.drop_words.setStyleSheet("background: transparent;")
        row.addWidget(self.drop_words, 1)
        self.shot = QPushButton()
        self.shot.setToolTip(tr("Add a screenshot of SprigCast"))
        self.shot.setAccessibleName(tr("Screenshot"))
        self.shot.setIcon(icons.icon("shutter", "#ffffff", 18))
        self.shot.setIconSize(QSize(18, 18))
        self.shot.setStyleSheet(theme.color_disc(36, SHOT_HUE))
        self.shot.setFixedSize(36, 36)
        self.shot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shot.clicked.connect(self._shot_menu)
        row.addWidget(self.shot)
        self.rec = QPushButton()
        self.rec.setAccessibleName(tr("Record"))
        self.rec.setIconSize(QSize(18, 18))
        self.rec.setStyleSheet(theme.pearl_disc(36))
        self.rec.setFixedSize(36, 36)
        self.rec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rec.clicked.connect(self._record)
        row.addWidget(self.rec)
        show.addWidget(self.drop)
        self.attached = QHBoxLayout()  # what's been added, each with its ×
        self.attached.setSpacing(6)
        self.attached_box = QWidget()
        self.attached_box.setStyleSheet("background: transparent;")
        wrap = QVBoxLayout(self.attached_box)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.addLayout(self.attached)
        show.addWidget(self.attached_box)
        # We'll add for you
        add = card("We'll Add For You", 8)
        chips = None
        try:
            words = problem_report.auto_summary(window)
        except Exception:  # noqa: BLE001  (chips are a nicety; the report still carries everything)
            log.warning("feedback: couldn't sum up what's sent", exc_info=True)
            words = []
        for at, (mark, text) in enumerate(zip(CHIP_MARKS, words, strict=False)):
            if at % 2 == 0:  # two to a row, so a long system line never pushes the card wider
                if chips is not None:
                    chips.addStretch(1)
                chips = QHBoxLayout()
                chips.setSpacing(6)
                add.addLayout(chips)
            short = text if len(text) <= 26 else text.split(" · ")[0]
            chip = QLabel(f"{mark} {short}")
            chip.setToolTip(text)
            chip.setStyleSheet(_chip_style())
            chips.addWidget(chip)
        if chips is not None:
            chips.addStretch(1)
        see = QLabel(f"<a style='color:{theme.ACCENT}; text-decoration:none' href='#'>{tr('See What’s Sent')}</a>"
                     f" <span style='color:{theme.LABEL}'>· {tr('never keys or passwords')}</span>")
        see.setStyleSheet("background: transparent; font-size: 12px; font-weight: 600;")
        see.linkActivated.connect(lambda _l: self._show_contents())
        add.addWidget(see)
        # Send, full width under the scrolling part
        self.send_button = self.add_buttons(tr("Send to SlothBloom"), None)
        self.button_row.takeAt(0)  # its stretch: the button fills the row
        self.send_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.send_button.setIcon(icons.icon("leaf", "#0c2b1a", 18))
        self.send_button.setIconSize(QSize(18, 18))
        self.send_button.setStyleSheet("QPushButton { border-radius: 16px; padding: 12px; font-size: 15px;"
                                       " font-weight: 900; }" + theme.SAVE_COLORS)
        self.finished.connect(self._closed)
        self._build_reports()
        self.set_kind(kind if kind in KINDS else "bug")
        self._show_attached()
        self._record_look()
        self._ready()
        self.title_box.setFocus()
        if has_reports():  # once, as the card opens: never on a timer (Root's plan, user 2026-12-04)
            self._fetch("list", problem_report.my_reports)

    # my reports -----------------------------------------------------------------------------------------------

    def _build_reports(self) -> None:
        """My Reports: the list of what this install sent, and one report's conversation with a reply box."""
        self.reports_page = QWidget()
        self.reports_page.setStyleSheet("background: transparent;")
        page = QVBoxLayout(self.reports_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(14)
        # the list
        self.list_card, box = section(tr("Sent From This Computer"), 6)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        box.addLayout(self.rows)
        self.list_note = QLabel()
        self.list_note.setWordWrap(True)
        self.list_note.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 12px;")
        box.addWidget(self.list_note)
        page.addWidget(self.list_card)
        # one report
        self.chat_head = QWidget()
        self.chat_head.setStyleSheet("background: transparent;")
        top = QHBoxLayout(self.chat_head)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        back = QPushButton()
        back.setToolTip(tr("Back to My Reports"))
        back.setAccessibleName(tr("Back"))
        back.setIcon(icons.icon("chevron-left", theme.PEARL_INK, 18))
        back.setIconSize(QSize(18, 18))
        back.setStyleSheet(theme.pearl_disc(32))
        back.setFixedSize(32, 32)
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self.show_list)
        top.addWidget(back)
        self.chat_icon = QLabel()
        self.chat_icon.setStyleSheet("background: transparent;")
        top.addWidget(self.chat_icon)
        self.chat_title = QLabel()
        self.chat_title.setWordWrap(True)
        self.chat_title.setStyleSheet(f"background: transparent; color: {theme.TEXT_BRIGHT}; font-weight: 900;"
                                      " font-size: 14px;")
        top.addWidget(self.chat_title, 1)
        self.chat_status = QHBoxLayout()
        top.addLayout(self.chat_status)
        page.addWidget(self.chat_head)
        self.chat_card, chat = section(tr("Conversation"), 10)
        self.bubbles = QVBoxLayout()
        self.bubbles.setSpacing(10)
        chat.addLayout(self.bubbles)
        page.addWidget(self.chat_card)
        self.reply_card, reply = section(tr("Reply"), 8)
        self.reply_box = QPlainTextEdit()
        self.reply_box.setPlaceholderText(tr("Write back to the SlothBloom team…"))
        self.reply_box.setFixedHeight(60)
        self.reply_box.textChanged.connect(self._reply_ready)
        reply.addWidget(self.reply_box)
        send_row = QHBoxLayout()
        self.reply_note = QLabel()
        self.reply_note.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 12px;")
        send_row.addWidget(self.reply_note, 1)
        self.reply_button = QPushButton(tt("Send Reply"))
        self.reply_button.setIcon(icons.icon("leaf", "#0c2b1a", 16))
        self.reply_button.setIconSize(QSize(16, 16))
        self.reply_button.setStyleSheet("QPushButton { border-radius: 16px; padding: 9px 20px; font-weight: 900; }"
                                        + theme.SAVE_COLORS)
        self.reply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reply_button.clicked.connect(self._send_reply)
        send_row.addWidget(self.reply_button)
        reply.addLayout(send_row)
        page.addWidget(self.reply_card)
        self.body.addWidget(self.reports_page)
        self.reports_page.hide()

    def show_page(self, which: str) -> None:
        reports = which == "reports"
        (self.reports_tab if reports else self.send_tab).setChecked(True)
        self.send_page.setVisible(not reports)
        self.reports_page.setVisible(reports)
        self.send_button.parentWidget().setVisible(not reports)  # Send to SlothBloom's bar
        if reports:
            self.show_list()

    def show_list(self) -> None:
        self.open_id = None
        for part in (self.chat_head, self.chat_card, self.reply_card):
            part.hide()
        self.list_card.show()
        self._fill_list()

    def _fetch(self, what: str, job, *args) -> None:
        from sprigcast.core import workers

        def work():
            try:
                answer = job(*args)
            except Exception as exc:  # noqa: BLE001  (offline, or the inbox said no: worded on the card)
                log.warning("feedback: my reports %s: %s", what, exc)
                answer = exc
            try:
                self.fetched.emit(what, answer)
            except RuntimeError:  # the card closed meanwhile
                pass

        workers.run(work, name=f"feedback-{what}")

    def _fetched(self, what: str, answer) -> None:
        failed = isinstance(answer, Exception)
        if what == "list":
            self.reports = None if failed else list(answer or [])
            self._list_problem = failed
            self._show_unread()
            if self.reports_page.isVisible() and self.open_id is None:
                self._fill_list()
        elif what == "thread":
            if self.open_id is not None:
                self._fill_thread(None if failed else answer)
        elif what == "reply":
            self.reply_button.setEnabled(True)
            if failed:
                self.reply_note.setText(tr("Couldn't send it. Try again in a moment."))
            else:
                self.reply_box.clear()
                self.reply_note.setText(tr("Sent"))
                if self.open_id is not None:
                    self._fetch("thread", problem_report.report_thread, self.open_id)

    def _show_unread(self) -> None:
        new = sum(1 for report in self.reports or [] if report.get("unread"))
        self.reports_tab.setText(tt("My Reports") + (f"  ·  {tr('{n} New', n=new)}" if new else ""))

    def _clear(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
            elif item.layout() is not None:
                self._clear(item.layout())

    def _fill_list(self) -> None:
        self._clear(self.rows)
        if self.reports is None:
            self.list_note.setText(tr("Couldn't reach SlothBloom. Try again later.")
                                   if getattr(self, "_list_problem", False) else tr("Looking for replies…"))
            return
        if not self.reports:
            self.rows.addWidget(self._empty())
            self.list_note.setText("")
            return
        for report in self.reports:
            self.rows.addWidget(self._row(report))
        self.list_note.setText(tr("Replies show up here when SprigCast opens. Kept for 90 days."))

    def _empty(self) -> QWidget:
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        col = QVBoxLayout(holder)
        col.setSpacing(6)
        art = _sloth("napping", 110, self.devicePixelRatioF() or 1.0)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(art)
        for words, look in ((tt("No Reports Yet"), f"color:{theme.TEXT_BRIGHT}; font-size:16px; font-weight:900;"),
                            (tr("Anything you send lands here, with our replies."),
                             f"color:{theme.LABEL}; font-size:13px;")):
            line = QLabel(words)
            line.setAlignment(Qt.AlignmentFlag.AlignCenter)
            line.setWordWrap(True)
            line.setStyleSheet("background: transparent;" + look)
            col.addWidget(line)
        go = QPushButton(tt("Send Feedback"))
        go.setStyleSheet("QPushButton { border-radius: 14px; padding: 8px 18px; font-weight: 800; }"
                         + theme.SAVE_COLORS)
        go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.clicked.connect(lambda: self.show_page("send"))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(go)
        row.addStretch(1)
        col.addLayout(row)
        return holder

    def _row(self, report: dict) -> QWidget:
        from sprigcast.app.live_stage import Elided

        unread = bool(report.get("unread"))
        _words, glyph, hue, _art, _line = KINDS.get(report.get("kind"), KINDS["bug"])
        row = _Row(lambda: self.open_report(report))
        row.setObjectName("fbReport")
        row.setStyleSheet(f"#fbReport {{ background: {theme.RAISED}; border: 1px solid"
                          f" {theme.CARD_EDGE if unread else theme.EDGE}; border-radius: 14px; }}"
                          f"#fbReport:hover {{ border-color: {theme.EDGE_STRONG}; }}")
        row.setMinimumHeight(62)
        line = QHBoxLayout(row)
        line.setContentsMargins(10, 8, 12, 8)
        line.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(icons.tile_icon(glyph, hue, 32).pixmap(32, 32))
        icon.setStyleSheet("background: transparent;")
        line.addWidget(icon)
        col = QVBoxLayout()
        col.setSpacing(1)
        title = Elided(report.get("title") or tt(KINDS.get(report.get("kind"), KINDS["bug"])[0]))
        title.setStyleSheet(f"background: transparent; color: {theme.TEXT_BRIGHT}; font-size: 13px;"
                            f" font-weight: {900 if unread else 700};")
        col.addWidget(title)
        sub = QLabel((f"<b style='color:{theme.INFO}'>● {tt('New Reply')}</b>  ·  " if unread else "")
                     + when(report.get("date")))
        sub.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 11px;")
        col.addWidget(sub)
        line.addLayout(col, 1)
        line.addWidget(_status_chip(report.get("status")), 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def open_report(self, report: dict) -> None:
        self.open_id = report.get("id")
        report["unread"] = False  # read now (the inbox marks it as it hands the conversation over)
        self._show_unread()
        self.list_card.hide()
        _words, glyph, hue, _art, _line = KINDS.get(report.get("kind"), KINDS["bug"])
        self.chat_icon.setPixmap(icons.tile_icon(glyph, hue, 30).pixmap(30, 30))
        self.chat_title.setText(report.get("title") or "")
        self._set_status(report.get("status"))
        self._clear(self.bubbles)
        waiting = QLabel(tr("Opening the conversation…"))
        waiting.setStyleSheet(f"background: transparent; color: {theme.LABEL};")
        self.bubbles.addWidget(waiting)
        self.reply_note.setText("")
        self._reply_ready()
        for part in (self.chat_head, self.chat_card, self.reply_card):
            part.show()
        self._fetch("thread", problem_report.report_thread, self.open_id)

    def _set_status(self, status) -> None:
        self._clear(self.chat_status)
        self.chat_status.addWidget(_status_chip(status), 0, Qt.AlignmentFlag.AlignVCenter)

    def _fill_thread(self, thread) -> None:
        self._clear(self.bubbles)
        if thread is None:
            problem = QLabel(tr("Couldn't open it. Try again later."))
            problem.setStyleSheet(f"background: transparent; color: {theme.LABEL};")
            self.bubbles.addWidget(problem)
            return
        if thread.get("status"):
            self._set_status(thread["status"])
            for report in self.reports or []:
                if report.get("id") == self.open_id:
                    report["status"] = thread["status"]
        for message in thread.get("messages") or []:
            self.bubbles.addLayout(self._bubble(message))

    def _bubble(self, message: dict) -> QHBoxLayout:
        mine = message.get("from") != "slothbloom"
        row = QHBoxLayout()
        row.setSpacing(8)
        bubble = QFrame()
        bubble.setObjectName("fbBubble")
        corner = "border-bottom-right-radius: 4px;" if mine else "border-bottom-left-radius: 4px;"
        bubble.setStyleSheet(f"#fbBubble {{ background: {theme.SELECT_SOFT if mine else theme.RAISED};"
                             f" border: 1px solid {theme.SELECT_EDGE if mine else theme.EDGE}; border-radius: 14px;"
                             f" {corner} }}")
        col = QVBoxLayout(bubble)
        col.setContentsMargins(12, 8, 12, 8)
        col.setSpacing(3)
        name = QLabel(tt("You") if mine else tt("SlothBloom Team"))
        name.setStyleSheet(f"background: transparent; color: {theme.TEXT_BRIGHT if mine else theme.ACCENT};"
                           " font-size: 11px; font-weight: 900;")
        col.addWidget(name)
        text = QLabel(str(message.get("text") or ""))
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.setStyleSheet(f"background: transparent; color: {theme.TEXT_BRIGHT}; font-size: 13px;")
        # a wrapped label shrinks to a narrow column unless told how wide its words want to be
        font = text.font()
        font.setPixelSize(13)
        from PySide6.QtGui import QFontMetrics

        text.setMinimumWidth(min(BUBBLE_TEXT_MAX, QFontMetrics(font).horizontalAdvance(text.text()) + 4))
        col.addWidget(text)
        extra = message.get("attachments")
        meta = QLabel(when(message.get("at")) + (f"  ·  📎 {extra}" if extra else ""))
        meta.setStyleSheet(f"background: transparent; color: {theme.LABEL}; font-size: 10px;")
        col.addWidget(meta)
        bubble.setMaximumWidth(BUBBLE_TEXT_MAX + 26)
        if mine:
            row.addStretch(1)
            row.addWidget(bubble)
        else:
            row.addWidget(_sloth("welcome", 30, self.devicePixelRatioF() or 1.0), 0, Qt.AlignmentFlag.AlignBottom)
            row.addWidget(bubble)
            row.addStretch(1)
        return row

    def _reply_ready(self) -> None:
        self.reply_button.setEnabled(bool(self.reply_box.toPlainText().strip()))

    def _send_reply(self) -> None:
        text = self.reply_box.toPlainText().strip()
        if not text or self.open_id is None:
            return
        self.reply_button.setEnabled(False)
        self.reply_note.setText(tr("Sending…"))
        self._fetch("reply", problem_report.reply, self.open_id, text)

    # kind ---------------------------------------------------------------------------------------------------

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        self.tiles[kind].setChecked(True)
        _words, _glyph, _hue, art, line = KINDS[kind]
        from sprigcast.app import empty

        picture = QPixmap(str(empty._file(art)))
        if not picture.isNull():
            ratio = self.devicePixelRatioF() or 1.0
            picture = picture.scaledToHeight(round(62 * ratio), Qt.TransformationMode.SmoothTransformation)
            picture.setDevicePixelRatio(ratio)
            self.sloth.setPixmap(picture)
        self.hello.setText(tr(line))

    def _ready(self) -> None:
        self.send_button.setEnabled(bool(self.note.toPlainText().strip()))

    # pictures and clip ----------------------------------------------------------------------------------

    def pick_pictures(self) -> None:
        picked, _ = QFileDialog.getOpenFileNames(self, tr("Add pictures"), str(Path.home()),
                                                 tr("Pictures") + " (" + " ".join("*" + t for t in PICTURE_TYPES)
                                                 + ")")
        self.add_pictures([Path(p) for p in picked])

    def add_pictures(self, paths: list[Path]) -> None:
        for path in paths:
            if path.suffix.lower() in PICTURE_TYPES and path not in self.pictures \
                    and len(self.pictures) < MAX_PICTURES:
                self.pictures.append(path)
        self._show_attached()

    def _shot_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        menu.addAction(tt("SprigCast Window")).triggered.connect(lambda: self._screenshot("window"))
        menu.addAction(tt("What's On Air")).triggered.connect(lambda: self._screenshot("canvas"))
        menu.popup(self.shot.mapToGlobal(self.shot.rect().bottomLeft()))
        self._menu = menu

    def _screenshot(self, which: str) -> None:
        if len(self.pictures) >= MAX_PICTURES:
            return
        path = problem_report.grab_screenshot(self.window_, which)
        if path is not None:
            self.add_pictures([path])

    def _record(self) -> None:
        if self.recording is not None:  # Stop
            self.recording.stop()
            return
        self._left = problem_report.CLIP_SECONDS
        self.recording = problem_report.start_clip(self.window_, problem_report.CLIP_SECONDS, self._clip_done)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._count)
        self._tick.start(1000)
        self._record_look()

    def _count(self) -> None:
        self._left = max(0, self._left - 1)
        self._record_look()

    def _clip_done(self, path) -> None:
        if getattr(self, "_tick", None) is not None:
            self._tick.stop()
        self.recording = None
        if path is not None:
            self.clip = Path(path)
        self._record_look()
        self._show_attached()

    def _record_look(self) -> None:
        if self.recording is not None:
            self.rec.setIcon(icons.icon("stop" if "stop" in icons.NAMES else "record", REC_INK, 18))
            self.rec.setToolTip(tr("Recording: {seconds} s left. Click to stop", seconds=self._left))
        else:
            self.rec.setIcon(icons.icon("record", REC_INK, 18))
            self.rec.setToolTip(tr("Record a short clip of what's on air ({seconds} s)",
                                   seconds=problem_report.CLIP_SECONDS))

    def _show_attached(self) -> None:
        while self.attached.count():
            item = self.attached.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for path in self.pictures:
            self.attached.addWidget(self._thumb(path))
        if self.clip is not None:
            chip = QPushButton(f"🎬 {tr('Clip')}  ×")
            chip.setToolTip(tr("Remove the clip"))
            chip.setStyleSheet(_chip_style().replace("QLabel", "QPushButton"))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(self._drop_clip)
            self.attached.addWidget(chip)
        self.attached.addStretch(1)
        self.attached_box.setVisible(bool(self.pictures) or self.clip is not None)
        left = MAX_PICTURES - len(self.pictures)
        self.drop_words.setText(
            f"<b style='color:{theme.TEXT_BRIGHT}'>{tr('Drop Pictures Here')}</b><br>"
            f"<span style='color:{theme.LABEL}; font-size:12px'>"
            + (tr("or click to pick · up to {n}", n=MAX_PICTURES) if not self.pictures
               else tr("{n} added · {left} more", n=len(self.pictures), left=left)) + "</span>")
        self.drop.setEnabled(left > 0)
        self.shot.setEnabled(left > 0)

    def _thumb(self, path: Path) -> QWidget:
        button = QPushButton()
        picture = QPixmap(str(path))
        if not picture.isNull():
            button.setIcon(picture.scaled(44, 44, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                          Qt.TransformationMode.SmoothTransformation))
        button.setIconSize(QSize(40, 40))
        button.setFixedSize(46, 46)
        button.setToolTip(tr("{name}: click to remove", name=path.name))
        button.setAccessibleName(tr("Remove {name}", name=path.name))
        button.setStyleSheet(f"QPushButton {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                             " border-radius: 10px; padding: 0; }"
                             f"QPushButton:hover {{ border-color: {theme.BAD}; }}")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self._drop_picture(path))
        return button

    def _drop_picture(self, path: Path) -> None:
        if path in self.pictures:
            self.pictures.remove(path)
        self._show_attached()

    def _drop_clip(self) -> None:
        self.clip = None
        self._show_attached()

    # see what's sent, send -------------------------------------------------------------------------------

    def _show_contents(self) -> None:
        from sprigcast.app import tester_report
        from sprigcast.app.modal import modal
        from sprigcast.core import workers

        folder = Path(tempfile.mkdtemp(prefix="sprigcast-report-"))
        try:
            path = workers.wait_answering(
                lambda: problem_report.make(folder / tester_report.default_name(), self.note.toPlainText(), True,
                                            None, self.window_, kind=self.kind, title=self.title_box.text(),
                                            images=list(self.pictures), clip=self.clip))
        except OSError as exc:
            log.warning("feedback: couldn't build it to show: %s", exc)
            return
        modal(problem_report.ContentsCard(path, self))

    def _closed(self, result: int) -> None:
        if self.recording is not None:
            self.recording.stop()
        if not result:
            log.info("feedback: closed without sending")
            return
        log.info("feedback: sending a %s (%d pictures%s)", self.kind, len(self.pictures),
                 ", a clip" if self.clip else "")
        self.sent = problem_report.send_report(self.window_, self.note.toPlainText(), True, kind=self.kind,
                                               title=self.title_box.text(), images=list(self.pictures),
                                               clip=self.clip)


def ask(window, kind: str = "bug") -> FeedbackCard:
    """Show the card without holding the window (the stream and canvases go on)."""
    card = FeedbackCard(window, kind)
    card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    card.show()
    return card
