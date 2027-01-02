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
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, problem_report, theme
from sprigcast.app.card import CardDialog
from sprigcast.core import lang
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

MAX_PICTURES = 10
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
SHOT_HUE = "#8f5e3c"  # Screenshot's own cocoa (colour sheet)
REC_INK = "#e0303e"
# kind: (tile words, pack glyph, tile colour, sloth picture, its line)
KINDS = {
    "bug": ("Something Broke", "bug", "orange", "trouble",
            "Something broke? Tell us what happened and we'll fix it."),
    "idea": ("An Idea", "bulb", "amber", "happy", "Love a new idea! Tell us what would make SprigCast better."),
    "question": ("A Question", "info", "blue", "welcome",
                 "Ask away. A real person on the SlothBloom team reads every note."),
}
KIND_LINES = {"bug": "We Fix It Fast", "idea": "Make SprigCast Better", "question": "We Write Back"}
ADD_NAMES = ("Log", "System", "Version", "Cameras")  # problem_report.auto_summary's order
ADD_ORDER = ("Log", "Version", "System", "Cameras")  # (Petal set 6) as the grid reads
# (0.8 flat, Petal set 6) sizes from her drawing: the card, the right-hand pane, My Reports' list and height
WIDE, NARROW = 1000, 940
SIDE, SIDE_NARROW, SIDE_SMALL = 340, 310, 250
SMALL = 900  # a card narrower than this (a small screen): the side pane and the kind tiles slim down
LIST, LIST_NARROW = 350, 320
NARROW_SCREEN = 1180  # under this screen width: the narrower sizes
REPORTS_H = 400
KIND_H = 58
EDGE = 24  # bars, rows and boxes start here
BUBBLE_TEXT_MAX = 300  # a message bubble's words at most this wide
STATUS_INK = "#10181f"  # (Petal set 6) a status badge is filled, its words dark in both looks
STATUS_FILLS = {"sent": "#a9b3ad", "in review": "#e6c55a", "answered": "#7fb8ff", "fixed": "#4fd88f"}  # both looks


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
    clock = lang.clock(at)
    if at.date() == now.date():
        return tr("Today, {time}", time=clock)
    if at.year == now.year:
        return f"{at:%b} {at.day}"
    return f"{at:%b} {at.day}, {at.year}"


def _status_chip(status) -> QLabel:
    word = status_word(status)
    hue = STATUS_FILLS.get(word, STATUS_FILLS["sent"])
    chip = QLabel(tt(word.title()))
    chip.setObjectName("fbStatus")
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    chip.setFixedHeight(22)
    chip.setStyleSheet(f"#fbStatus {{ color: {STATUS_INK}; background: {hue}; border: none; border-radius: 7px;"
                       " padding: 0px 9px; font-size: 12px; font-weight: 800; }")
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
        self.setStyleSheet(f"#fbDrop {{ background: transparent; border: 1.5px dashed {edge};"
                           " border-radius: 10px; }")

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


class _Kind(QPushButton):
    """(0.8 flat, Petal set 6) one kind tile: its coloured tile, the name and a line under it; a thin edge, the
    pearl ring when picked."""

    def __init__(self, key: str, small: bool = False):
        super().__init__()
        words, glyph, hue, _art, line = KINDS[key]
        self.setObjectName("fbKind")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr(line))
        self.setAccessibleName(tt(words))
        self.setFixedHeight(KIND_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(f"QPushButton#fbKind {{ background: transparent; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; text-align: left; padding: 0; }"
                           f"QPushButton#fbKind:hover {{ background: {theme.SELECT_BG}; }}"
                           f"QPushButton#fbKind:checked {{ background: {theme.RAISED};"
                           f" border: 2px solid {theme.TEXT_BRIGHT}; }}"
                           "QPushButton#fbKind QLabel { background: transparent; border: none; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 10, 0)
        row.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.tile_icon(glyph, hue, 32).pixmap(32, 32))
        row.addWidget(mark)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addStretch(1)
        name = QLabel(tt(words))
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800;")
        under = QLabel(tt(KIND_LINES[key]))
        under.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 600;")
        col.addWidget(name)
        col.addWidget(under)
        under.setVisible(not small)  # (Poppy, small screens) the name alone; the line stays in the tooltip
        col.addStretch(1)
        row.addLayout(col, 1)

    def sizeHint(self) -> QSize:  # noqa: N802 (its layout's, never a text button's)
        return QSize(self.layout().sizeHint().width(), KIND_H)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.layout().minimumSize().width(), KIND_H)


def _line(down: bool = False) -> QFrame:
    """(flat) one hairline: between the two panes (down) or under a row."""
    line = QFrame()
    if down:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


def _no_top(frame: QFrame) -> None:
    """A title bar right under the head bar's own line: no second line on top."""
    frame.bar.setStyleSheet(frame.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
    _even(frame)


def _even(frame: QFrame) -> None:
    """Every bar on this card 40 px, as the bars that carry a note: side by side they line up."""
    frame.bar.setStyleSheet(frame.bar.styleSheet().replace("padding: 8px 20px 8px 20px;", "padding: 0px 20px 0px 20px;"))
    frame.bar.setFixedHeight(40)


def _well() -> QWidget:
    holder = QWidget()
    holder.setObjectName("fbWell")
    holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    holder.setStyleSheet(f"#fbWell {{ background: {theme.BG}; border: none; }}")
    return holder


class FeedbackCard(CardDialog):
    fetched = Signal(str, object)  # (what: "list" / "thread" / "reply", the answer or an Exception), from a worker

    def __init__(self, window, kind: str = "bug"):
        from sprigcast.app import pop_look
        from sprigcast.app.card import BAR_BUTTON, flat_bar_row, flat_section, screen_room

        room = screen_room(window) if window is not None else None
        self.tight = room is not None and room.width() < NARROW_SCREEN
        wide = NARROW if self.tight else WIDE
        if room is not None:
            wide = min(wide, room.width() - 24)
        self.small = wide < SMALL  # (Poppy, an 800 px screen: the side pane ran off the card) a narrower side
        super().__init__("Help SprigCast Grow", window, width=wide)
        # (0.8 flat, Petal set 6) head bar with the tile, the title and the two tabs; two panes split by a line;
        # a foot bar with Close and Send; no red x
        self.flat_shell(("chat", "green"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.window_ = window
        self.pictures: list[Path] = []
        self.clip: Path | None = None
        self.recording = None
        self.sent = None
        self.reports: list[dict] | None = None
        self.open_id = None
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
        from sprigcast.app.segmented import room_for_bold

        for tab in (self.send_tab, self.reports_tab):
            room_for_bold(tab)  # (Petal 421) the same side room on both, picked or not
            tab.setCheckable(True)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            self.tab_group.addButton(tab)
            tab_row.addWidget(tab)
        self.send_tab.setChecked(True)
        self.send_tab.clicked.connect(lambda: self.show_page("send"))
        self.reports_tab.clicked.connect(lambda: self.show_page("reports"))
        self._head.layout().addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignVCenter)
        self.tabs.setVisible(has_reports())
        self.send_page = QWidget()
        self.send_page.setStyleSheet("background: transparent;")
        page = QHBoxLayout(self.send_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self.body.addWidget(self.send_page)
        left = QVBoxLayout()
        left.setSpacing(0)
        page.addLayout(left, 1)
        page.addWidget(_line(down=True))
        side = QWidget()
        side.setFixedWidth(SIDE_SMALL if self.small else SIDE_NARROW if self.tight else SIDE)
        right = QVBoxLayout(side)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        page.addWidget(side)
        # What's on your mind: three tiles
        mind, box = flat_section("What's on Your Mind?", 0, (EDGE, 12, 20, 12))
        _no_top(mind)
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self.kinds = QButtonGroup(self)
        self.tiles: dict[str, QPushButton] = {}
        for key in KINDS:
            tile = _Kind(key, self.small)
            tile.clicked.connect(lambda _on=False, k=key: self.set_kind(k))
            self.kinds.addButton(tile)
            self.tiles[key] = tile
            tiles.addWidget(tile, 1)
        box.addLayout(tiles)
        left.addWidget(mind)
        # Tell us
        tell_frame, tell = flat_section("Tell Us", 8, (EDGE, 12, 20, 14))
        _even(tell_frame)
        self.title_box = QLineEdit()
        self.title_box.setMaxLength(problem_report.TITLE_MAX)
        self.title_box.setPlaceholderText(tr("A few words, like “Camera goes black”"))
        tell.addWidget(self.title_box)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText(tr("What happened, and what did you expect? (needed)"))
        room_h = room.height() if room is not None else 1080
        self.note.setMinimumHeight(130 if room_h < 820 else 160)
        self.note.textChanged.connect(self._ready)
        tell.addWidget(self.note, 1)
        left.addWidget(tell_frame, 1)
        # Show us: pictures, Screenshot, Record
        show, show_box = flat_section("Show Us", 8, (EDGE, 12, 20, 12))
        _no_top(show)
        bar = flat_bar_row(show)
        bar.addStretch(1)
        up_to = QLabel(tr("Up to {n} Pictures", n=MAX_PICTURES))
        up_to.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600; background: transparent;"
                            " border: none;")
        bar.addWidget(up_to)
        self.drop = _Drop(self)
        self.drop.setFixedHeight(54)
        row = QHBoxLayout(self.drop)
        row.setContentsMargins(12, 0, 12, 0)
        self.drop_words = QLabel()
        self.drop_words.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_words.setStyleSheet(f"background: transparent; border: none; color: {theme.MUTED};"
                                      " font-size: 13px; font-weight: 600;")
        row.addWidget(self.drop_words, 1)
        show_box.addWidget(self.drop)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.shot = pop_look.button("Screenshot", pop_look.PLAIN_PILL + BAR_BUTTON)
        self.shot.setToolTip(tr("Add a screenshot of SprigCast"))
        self.shot.setIcon(icons.icon("shutter", theme.TEXT_BRIGHT, 16))
        self.shot.setIconSize(QSize(16, 16))
        self.shot.clicked.connect(self._shot_menu)
        if self.small:  # (user rule 2026-12-19: small screens swap words for icons) the camera alone, its tip says
            self.shot.setText("")
            self.shot.setAccessibleName(tt("Screenshot"))
        buttons.addWidget(self.shot)
        self.rec = pop_look.button(tr("Record {seconds} s", seconds=problem_report.CLIP_SECONDS),
                                   pop_look.PLAIN_PILL + BAR_BUTTON)
        self.rec.setAccessibleName(tr("Record"))
        self.rec.setIconSize(QSize(14, 14))
        self.rec.clicked.connect(self._record)
        buttons.addWidget(self.rec)
        buttons.addStretch(1)
        show_box.addLayout(buttons)
        self.attached = QHBoxLayout()  # what's been added, each with its ×
        self.attached.setSpacing(6)
        self.attached_box = QWidget()
        self.attached_box.setStyleSheet("background: transparent;")
        wrap = QVBoxLayout(self.attached_box)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.addLayout(self.attached)
        show_box.addWidget(self.attached_box)
        right.addWidget(show)
        # We'll add for you: two by two, split by lines
        add, add_box = flat_section("We'll Add for You", 0, (0, 0, 0, 0))
        _even(add)
        try:
            words = problem_report.auto_summary(window)
        except Exception:  # noqa: BLE001  (the grid is a nicety; the report still carries everything)
            log.warning("feedback: couldn't sum up what's sent", exc_info=True)
            words = []
        grid = QGridLayout()
        grid.setSpacing(0)
        said = dict(zip(ADD_NAMES, words, strict=False))
        for at, name in enumerate(n for n in ADD_ORDER if n in said):
            cell = QLabel(f"<span style='color:{theme.ACCENT}'>✓</span>&nbsp;&nbsp;{tt(name)}")
            cell.setObjectName("fbAdd")
            cell.setToolTip(said[name])
            cell.setFixedHeight(40)
            right_line = f" border-right: 1px solid {theme.PANE_LINE};" if at % 2 == 0 else ""
            cell.setStyleSheet(f"#fbAdd {{ background: transparent; color: {theme.TEXT_BRIGHT}; font-size: 13px;"
                               f" font-weight: 700; padding-left: {EDGE}px; border: none;"
                               f" border-bottom: 1px solid {theme.PANE_LINE};{right_line} }}")
            grid.addWidget(cell, at // 2, at % 2)
        add_box.addLayout(grid)
        right.addWidget(add)
        well = _well()
        lay = QVBoxLayout(well)
        lay.setContentsMargins(EDGE, 10, 20, 10)
        see = QLabel(f"<a style='color:{theme.MUTED}; text-decoration:none' href='#'>{tr('See What’s Sent')} ›</a>")
        see.setToolTip(tr("never keys or passwords").capitalize())
        see.setStyleSheet("background: transparent; font-size: 13px; font-weight: 800;")
        see.linkActivated.connect(lambda _l: self._show_contents())
        lay.addWidget(see)
        lay.addStretch(1)
        right.addWidget(well, 1)
        # Close and Send, in the foot bar
        self.send_button = self.add_buttons(tr("Send to SlothBloom"), "Close")
        self.close_button = self.button_row.itemAt(1).widget()  # (after the stretch)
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
        """My Reports: what this install sent on the left, the picked one's conversation and a reply box at the
        right (Petal set 6)."""
        self.reports_page = QWidget()
        self.reports_page.setStyleSheet("background: transparent;")
        self.reports_page.setMinimumHeight(REPORTS_H)
        page = QHBoxLayout(self.reports_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        # the list
        self.list_card = QWidget()
        self.list_card.setFixedWidth(LIST_NARROW if self.tight else LIST)
        col = QVBoxLayout(self.list_card)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        from sprigcast.app.card import flat_section

        listed, box = flat_section("Sent From This Computer", 0, (0, 0, 0, 0))
        _no_top(listed)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        box.addLayout(self.rows)
        col.addWidget(listed)
        col.addStretch(1)
        col.addWidget(_line())
        self.list_note = QLabel()
        self.list_note.setWordWrap(True)
        self.list_note.setStyleSheet(f"background: transparent; color: {theme.MUTED}; font-size: 12px;"
                                     f" font-weight: 600; padding: 9px 20px 9px {EDGE}px;")
        col.addWidget(self.list_note)
        page.addWidget(self.list_card)
        self._split = _line(down=True)
        page.addWidget(self._split)
        # one report
        talk = QVBoxLayout()
        talk.setSpacing(0)
        page.addLayout(talk, 1)
        self.chat_card = QWidget()
        chat_col = QVBoxLayout(self.chat_card)
        chat_col.setContentsMargins(0, 0, 0, 0)
        chat_col.setSpacing(0)
        self.chat_head = QFrame()
        self.chat_head.setObjectName("fbChatBar")
        self.chat_head.setMinimumHeight(40)
        self.chat_head.setStyleSheet(f"#fbChatBar {{ background: {theme.PANE_TITLE}; border: none;"
                                     f" border-bottom: 1px solid {theme.PANE_LINE}; }}"
                                     " #fbChatBar QLabel { background: transparent; border: none; }")
        top = QHBoxLayout(self.chat_head)
        top.setContentsMargins(EDGE, 8, 20, 8)
        top.setSpacing(8)
        self.chat_title = QLabel()
        self.chat_title.setWordWrap(True)  # (Petal 421) never cut
        self.chat_title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800;"
                                      f" font-size: {theme.SECTION_TITLE_PX - 1}px;")
        top.addWidget(self.chat_title, 1)
        self.chat_id = QLabel()
        self.chat_id.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600;")
        top.addWidget(self.chat_id, 0, Qt.AlignmentFlag.AlignVCenter)
        self.chat_status = QHBoxLayout()
        top.addLayout(self.chat_status)
        chat_col.addWidget(self.chat_head)
        thread = _well()
        self.bubbles = QVBoxLayout()
        self.bubbles.setSpacing(10)
        inner = QVBoxLayout(thread)
        inner.setContentsMargins(16, 16, 16, 16)
        inner.addLayout(self.bubbles)
        inner.addStretch(1)
        chat_col.addWidget(thread, 1)
        self.reply_card = QFrame()
        self.reply_card.setObjectName("fbReply")
        self.reply_card.setStyleSheet(f"#fbReply {{ background: transparent; border: none;"
                                      f" border-top: 1px solid {theme.PANE_LINE}; }}")
        send_row = QHBoxLayout(self.reply_card)
        send_row.setContentsMargins(16, 10, 16, 10)
        send_row.setSpacing(10)
        self.reply_box = QPlainTextEdit()
        self.reply_box.setPlaceholderText(tr("Write back to the SlothBloom team…"))
        self.reply_box.setFixedHeight(36)
        self.reply_box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reply_box.textChanged.connect(self._reply_ready)
        send_row.addWidget(self.reply_box, 1)
        self.reply_note = QLabel()
        self.reply_note.setStyleSheet(f"background: transparent; color: {theme.MUTED}; font-size: 12px;"
                                      " font-weight: 600;")
        send_row.addWidget(self.reply_note)
        from sprigcast.app import pop_look
        from sprigcast.app.card import BAR_BUTTON

        self.reply_button = pop_look.button("Send Reply", pop_look.GO_PILL + BAR_BUTTON)
        self.reply_button.clicked.connect(self._send_reply)
        send_row.addWidget(self.reply_button)
        chat_col.addWidget(self.reply_card)
        talk.addWidget(self.chat_card, 1)
        self.pick_note = _well()  # nothing open yet
        note_box = QVBoxLayout(self.pick_note)
        note_box.setContentsMargins(EDGE, 14, 20, 14)
        words = QLabel(tr("Pick a report to see the conversation."))
        words.setStyleSheet(f"background: transparent; color: {theme.MUTED}; font-weight: 600;")
        note_box.addWidget(words)
        note_box.addStretch(1)
        talk.addWidget(self.pick_note, 1)
        self.body.addWidget(self.reports_page)
        self.reports_page.hide()

    def show_page(self, which: str) -> None:
        reports = which == "reports"
        (self.reports_tab if reports else self.send_tab).setChecked(True)
        self.send_page.setVisible(not reports)
        self.reports_page.setVisible(reports)
        self.send_button.setVisible(not reports)  # Send to SlothBloom is the other page's; Close stays
        self.close_button.setDefault(reports)
        if reports:
            self.show_list()

    def show_list(self) -> None:
        self.open_id = None
        self.chat_card.hide()
        self.pick_note.show()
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
        self.reports_tab.setText(tt("My Reports") + (f" · {new}" if new else ""))
        from sprigcast.app.segmented import room_for_bold

        room_for_bold(self.reports_tab)  # its new words: room for them lit

    def _clear(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()  # (gone at once: a row waiting to be deleted was still drawn under the bar)
                item.widget().deleteLater()
            elif item.layout() is not None:
                self._clear(item.layout())

    def _fill_list(self) -> None:
        self._clear(self.rows)
        if self.reports is None:
            self.list_note.setText(tr("Couldn't reach SlothBloom. Try again later.")
                                   if getattr(self, "_list_problem", False) else tr("Looking for replies…"))
            return
        self._one_note(not self.reports)
        if not self.reports:
            self.rows.addWidget(self._empty())
            self.list_note.setText("")
            return
        for report in self.reports:
            self.rows.addWidget(self._row(report))
        self.list_note.setText(tr("Replies show up here when SprigCast opens. Kept for 90 days."))

    def _one_note(self, empty: bool) -> None:
        """(Dew G9) with no reports, "No Reports Yet" sat beside "Pick a report to see the conversation": the empty
        list takes the whole page and says it once."""
        width = LIST_NARROW if self.tight else LIST
        if empty:
            self.list_card.setMinimumWidth(width)
            self.list_card.setMaximumWidth(16777215)
        else:
            self.list_card.setFixedWidth(width)
        self.pick_note.setVisible(not empty and self.open_id is None)
        self._split.setVisible(not empty)
        if empty and not getattr(self, "_said_empty", False):
            self._said_empty = True
            log.info("feedback: my reports is empty; the list takes the page")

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
        """(flat) one report: a blue dot when there's a reply to read, its name, its number and day, its badge."""
        from sprigcast.app.live_stage import Elided

        unread = bool(report.get("unread"))
        picked = report.get("id") is not None and report.get("id") == self.open_id
        row = _Row(lambda: self.open_report(report))
        row.setObjectName("fbReport")
        row.setStyleSheet(f"#fbReport {{ background: {theme.RAISED if picked else 'transparent'}; border: none;"
                          f" border-bottom: 1px solid {theme.PANE_LINE}; }}"
                          f"#fbReport:hover {{ background: {theme.RAISED if picked else theme.SELECT_BG}; }}"
                          " #fbReport QLabel { background: transparent; border: none; }")
        row.setMinimumHeight(54)
        line = QHBoxLayout(row)
        line.setContentsMargins(EDGE - 16, 8, 16, 8)
        line.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        if unread:
            dot.setStyleSheet(f"background: {theme.INFO}; border-radius: 4px;")
            dot.setToolTip(tt("New Reply"))
        line.addWidget(dot)
        col = QVBoxLayout()
        col.setSpacing(1)
        title = QLabel(report.get("title") or tt(KINDS.get(report.get("kind"), KINDS["bug"])[0]))
        title.setWordWrap(True)  # (Petal 421) names are never cut: a long one takes a second line
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 800;")
        col.addWidget(title)
        bits = [str(report["id"])] if report.get("id") else []
        bits.append(when(report.get("date")))
        sub = Elided(" · ".join(b for b in bits if b))
        sub.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 600;")
        col.addWidget(sub)
        line.addLayout(col, 1)
        line.addWidget(_status_chip(report.get("status")), 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def open_report(self, report: dict) -> None:
        self.open_id = report.get("id")
        report["unread"] = False  # read now (the inbox marks it as it hands the conversation over)
        self._show_unread()
        self._fill_list()  # the picked row raised
        self.chat_title.setText(report.get("title") or tt(KINDS.get(report.get("kind"), KINDS["bug"])[0]))
        self.chat_id.setText(str(report.get("id") or ""))
        self._set_status(report.get("status"))
        self._clear(self.bubbles)
        waiting = QLabel(tr("Opening the conversation…"))
        waiting.setStyleSheet(f"background: transparent; color: {theme.LABEL};")
        self.bubbles.addWidget(waiting)
        self.reply_note.setText("")
        self._reply_ready()
        self.pick_note.hide()
        self.chat_card.show()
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
        """(Petal set 6) on the well: yours at the right on the pane shade, the team's at the left in soft green."""
        from PySide6.QtGui import QColor, QFontMetrics

        mine = message.get("from") != "slothbloom"
        dark = QColor(theme.PANEL).lightness() < 128
        fill, edge = ((theme.PANEL, theme.PANE_LINE) if mine else
                      ("#1c3a2b", "#2f6b4f") if dark else ("#d5ecd9", "#8fc3a0"))
        row = QHBoxLayout()
        row.setSpacing(8)
        bubble = QFrame()
        bubble.setObjectName("fbBubble")
        bubble.setStyleSheet(f"#fbBubble {{ background: {fill}; border: 1px solid {edge}; border-radius: 10px; }}"
                             " #fbBubble QLabel { background: transparent; border: none; }")
        col = QVBoxLayout(bubble)
        col.setContentsMargins(12, 8, 12, 8)
        col.setSpacing(2)
        extra = message.get("attachments")
        who = (tt("You") if mine else tt("SlothBloom Team")) + " · " + when(message.get("at"))
        name = QLabel(who + (f" · {tr('{n} Attached', n=extra)}" if extra else ""))
        name.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 800;")
        col.addWidget(name)
        text = QLabel(str(message.get("text") or ""))
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 600;")
        # a wrapped label shrinks to a narrow column unless told how wide its words want to be
        font = text.font()
        font.setPixelSize(13)
        text.setMinimumWidth(min(BUBBLE_TEXT_MAX, QFontMetrics(font).horizontalAdvance(text.text()) + 4))
        col.addWidget(text)
        bubble.setMaximumWidth(BUBBLE_TEXT_MAX + 26)
        if mine:
            row.addStretch(1)
            row.addWidget(bubble)
        else:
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
            self.rec.setIcon(icons.icon("stop" if "stop" in icons.NAMES else "record", REC_INK, 14))
            self.rec.setText(tr("{seconds} s", seconds=self._left) if self.small
                             else tr("Stop · {seconds} s", seconds=self._left))
            self.rec.setToolTip(tr("Recording: {seconds} s left. Click to stop", seconds=self._left))
        else:
            self.rec.setIcon(icons.icon("record", REC_INK, 14))
            self.rec.setText(tr("{seconds} s", seconds=problem_report.CLIP_SECONDS) if self.small
                             else tr("Record {seconds} s", seconds=problem_report.CLIP_SECONDS))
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
        self.drop_words.setText(tr("Drop Pictures Here") if not self.pictures
                                else tr("{n} added · {left} more", n=len(self.pictures), left=left))
        self.drop.setToolTip(tr("Drop pictures here, or click to pick"))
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
