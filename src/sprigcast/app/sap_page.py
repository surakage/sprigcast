"""Tools → Chat Bot → Sap (user 2026-12-16, mockup bramble/287): live data from a website in replies.

Sap lives only here (user: "so that it is not multiple places"): the Sap tab lists your Saps with their fields, the
editor on the right changes one, and Add a Sap (AddSapDialog) is three steps: pick a ready-made one or paste a link,
say who, tap a field. Every field is a chip: tapping it copies its fill-in ({sap:apex.rp}). Insert Sap in Write
Replies (insert_menu) opens the same fields. The fetching is sprigcast/chat_sap.py (Fir); here, only the look. A
fetch runs on a worker (the window's runner), never on this thread.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import FIELD_STYLE, PRIMARY_PILL, CardDialog, combo, section
from sprigcast.app.modal import modal
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

KEEP_FOR = ((10, "10 s"), (30, "30 s"), (60, "1 min"), (300, "5 min"), (600, "10 min"))
STYLES = (("commas", "12,394"), ("short", "12.4k"), ("plain", "12394"))
CHIPS_SHOWN = 6  # a Sap's card shows this many fields at most
TAG = (f"color: {theme.LABEL}; background: transparent; font-size: 11px; font-weight: 900; letter-spacing: 1px;")
TAG_WORDS = f"color: {theme.LABEL}; background: transparent; font-size: 12px; font-weight: 800;"  # (0.8 flat) no caps
BRIGHT = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;"
QUIET = f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;"
WORDS = f"color: {theme.TEXT}; font-weight: 600; background: transparent;"
SMALL_PILL = ("QPushButton { border-radius: 16px; padding: 6px 20px; font-size: 14px; font-weight: 800;"
              " min-height: 18px; }")
# Ready-made tiles: icon and colour per preset (chat_sap.PRESETS), and the last tile, Paste a Link
TILE_LOOK = {"apex": ("gamepad", "#e0525a", "RP, rank, level"), "valorant": ("target", "#ff7a7a", "rank, RR"),
             "fortnite": ("star", "#a98bff", "wins, K/D"), "followers": ("people", "#9a7be8", "follower count"),
             "song": ("note", "#ffb347", "Last.fm song"), "weather": ("drop", "#57a9e0", "where you are")}
LINK = "link"


def _sap():
    from sprigcast import chat_sap

    return chat_sap


def pill(words: str, colours: str, tip: str = "") -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(PRIMARY_PILL + colours + SMALL_PILL)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    if tip:
        button.setToolTip(tr(tip))
    return button


def plain_pill(words: str, tip: str = "") -> QPushButton:
    """A pill with no job colour (a small tool like Copy), in the app's own button look."""
    button = pill(words, "", tip)
    button.setStyleSheet(theme.button_style(14, "6px 20px") + SMALL_PILL)
    return button


def label(text: str, css: str, wrap: bool = False) -> QLabel:
    out = QLabel(text)
    out.setStyleSheet(css)
    out.setWordWrap(wrap)
    return out


def field(text: str = "", placeholder: str = "", secret: bool = False) -> QLineEdit:
    edit = QLineEdit(text)
    edit.setPlaceholderText(tr(placeholder) if placeholder else "")
    edit.setStyleSheet(FIELD_STYLE)
    if secret:
        edit.setEchoMode(QLineEdit.EchoMode.Password)
    return edit


def column(name: str, widget: QWidget) -> QVBoxLayout:
    from sprigcast.app.chat_bot_window import _column

    return _column(name, widget, fill=True)


def card(name: str) -> QFrame:
    frame = QFrame()
    frame.setObjectName(name)
    frame.setStyleSheet(f"#{name} {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                        " border-radius: 14px; }")
    return frame


class Chip(QPushButton):
    """A field and its value; picked: the green edge. Tapping it copies (or picks) its fill-in."""

    def __init__(self, key: str, value: str, picked: bool = False):
        shown = value if len(value) <= 28 else value[:27].rstrip() + "…"
        super().__init__(f"{key or tr('the answer')}  {shown}")
        self.key, self.value = key, value
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setToolTip(value if len(value) > 28 else "")
        self.set_picked(picked)

    def set_picked(self, on: bool) -> None:
        self.picked = on
        self.setStyleSheet(
            f"QPushButton {{ background: {theme.RAISED if on else theme.CHROME};"
            f" border: 1px solid {theme.ACCENT if on else theme.EDGE}; border-radius: 11px; padding: 3px 10px;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 700; font-size: 12px; }}"
            f"QPushButton:hover {{ border-color: {theme.ACCENT}; }}")


class FlowLayout(QLayout):
    """Chips in rows that wrap to the width, never clipped (user rule), as tall as its rows."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 6):
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self._items: list = []
        self._gap = spacing

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._lay(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._lay(rect, move=True)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _lay(self, rect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line:
                x, y, line = rect.x(), y + line + self._gap, 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._gap
            line = max(line, hint.height())
        return y + line - rect.y()


class Flow(QWidget):
    """A FlowLayout's holder: set_items swaps its chips."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        self.items: list[QWidget] = []
        self.flow = FlowLayout(self)
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_items(self, items: list[QWidget]) -> None:
        for old in self.items:
            self.flow.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self.items = items
        for item in items:
            self.flow.addWidget(item)
        self.updateGeometry()


def short_names(sap: dict) -> dict[str, str]:
    """{short name: path} a ready-made Sap names its fields by (fields_hint), else {}."""
    try:
        return dict(_sap().preset(sap.get("preset") or "")["fields_hint"])
    except (ValueError, KeyError):
        return {}


def fill_in(sap_name: str, key: str) -> str:
    return "{sap:" + sap_name + ("." + key if key else "") + "}"


def chips_for(sap: dict, found: dict[str, str], limit: int | None = None) -> list[tuple[str, str]]:
    """(name to show and use, value): a ready-made Sap's own short names first, then the rest by path."""
    names = short_names(sap)
    out = [(short, found[path]) for short, path in names.items() if path in found]
    taken = set(names.values())
    out += [(path, value) for path, value in found.items() if path not in taken]
    return out[:limit] if limit else out


def last_answer(sap: dict) -> dict[str, str] | None:
    """The fields of the Sap's last answer, from the cache (never fetches, never waits), or None."""
    chat_sap = _sap()
    try:
        parsed, _when = chat_sap.read(sap["url"], sap, fetch=False)
    except Exception:  # noqa: BLE001 (not read yet)
        return None
    return {k: chat_sap.styled(v, sap.get("style", "commas")) for k, v in chat_sap.flatten(parsed).items()}


def look(sap: dict | str, key: str = "") -> dict[str, Any]:
    """chat_sap.fields for the window, on a worker: an unsaved Sap with its typed key where the backend takes one."""
    chat_sap = _sap()
    if isinstance(sap, dict):
        try:
            return chat_sap.fields(sap, key=key)
        except TypeError:  # (the backend asks by name or link only)
            return chat_sap.fields(sap.get("url", ""))
    return chat_sap.fields(sap)


def copy(text: str, say: Callable[[str], None] | None = None) -> None:
    QGuiApplication.clipboard().setText(text)
    if say:
        say(tr("Copied {text}. Paste it into any reply.", text=text))


class SapPage(QWidget):
    """The Sap tab: your Saps on the left, the picked one on the right."""

    def __init__(self, window):
        super().__init__()
        self.bot_window = window
        self.picked: str | None = None
        self.answer: dict[str, str] = {}
        self.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        frame, box = section("", 10)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel(tt("Saps"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        from sprigcast.app.rewards_window import _tile_button

        self.add = _tile_button("add", theme.TOOL_TILES["add"], tr("Add a Sap"), tt("Add"))
        self.add.clicked.connect(self.add_sap)
        top.addWidget(self.add)
        box.addLayout(top)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        self.rows.addStretch(1)
        from sprigcast.app.chat_bot_window import _scroller

        self.list = _scroller(inner)
        box.addWidget(self.list, 1)
        self.hint = label(tr("Click a field to copy it, like {sap:apex.rp}. Any command or timed message can use it. "
                             "A Sap only asks the website when a reply needs it."), WORDS, wrap=True)
        box.addWidget(self.hint)
        self.empty = QWidget()  # (Dew, build 12: an empty page didn't say what a Sap is) one line and the way to start
        self.empty.setStyleSheet("background: transparent;")
        middle = QVBoxLayout(self.empty)
        middle.setSpacing(14)
        middle.addStretch(1)
        what = label(tr("A Sap puts live data in your chat replies, like your rank or the song playing."), BRIGHT,
                     wrap=True)
        what.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle.addWidget(what)
        self.first = pill("Add a Sap", theme.SAVE_COLORS)
        self.first.clicked.connect(self.add_sap)
        middle.addWidget(self.first, 0, Qt.AlignmentFlag.AlignCenter)
        middle.addStretch(1)
        box.addWidget(self.empty, 1)
        row.addWidget(frame, 1)

        frame, box = section("", 10)
        self.editor_title = label("", f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: "
                                      f"{theme.SECTION_TITLE_PX}px; background: transparent;")
        box.addWidget(self.editor_title)
        self.name = field(placeholder="apex")
        self.name.setMaxLength(20)
        self.name.setFixedWidth(130)
        self.url = field(placeholder="https://")
        self.url.setToolTip(tr("Where the Sap asks. {user}, {target} and {args} work inside it."))
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        top_row.addLayout(column("Name", self.name))
        top_row.addLayout(column("Link", self.url), 1)
        box.addLayout(top_row)
        self.key = field(secret=True)
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(8)
        key_row.addWidget(self.key, 1)
        self.get_key = pill("Get a Free Key", theme.INFO_COLORS, "Opens the site's page for a free key")
        self.get_key.clicked.connect(self._open_key_page)
        key_row.addWidget(self.get_key)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(key_row)
        self.key_label = QLabel(tt("Free Key"))
        self.key_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        box.addWidget(self.key_label)
        box.addWidget(holder)
        self.key_holder = holder
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.keep = combo()
        for seconds, words in KEEP_FOR:
            self.keep.addItem(tr(words), seconds)
        self.keep.setToolTip(tr("How long an answer is kept before the website is asked again"))
        grid.addLayout(column("Keep Answer For", self.keep), 0, 0)
        self.numbers = combo()
        for key, words in STYLES:
            self.numbers.addItem(words, key)
        grid.addLayout(column("Numbers", self.numbers), 0, 1)
        box.addLayout(grid)

        answer = card("sapAnswer")
        inside = QVBoxLayout(answer)
        inside.setContentsMargins(12, 10, 12, 10)
        inside.setSpacing(8)
        head = QHBoxLayout()
        self.answer_tag = label(tr("ANSWER"), TAG)
        head.addWidget(self.answer_tag)
        head.addStretch(1)
        self.test = pill("Test", theme.TEST_COLORS, "Ask the website now and show its answer. Nothing goes to chat.")
        self.test.clicked.connect(self._test)
        head.addWidget(self.test)
        inside.addLayout(head)
        self.fields = Flow()
        inside.addWidget(self.fields)
        self.stream_tag = label(tr("THIS STREAM"), TAG)
        inside.addWidget(self.stream_tag)
        self.extras = Flow()
        inside.addWidget(self.extras)
        use = QHBoxLayout()
        use.setSpacing(8)
        self.code = field()
        self.code.setReadOnly(True)
        use.addWidget(self.code, 1)
        # (user 2026-12-16 "make sure everything follows the branding") one colour per job: slate is Cancel's, so
        # Copy is a plain pill and Get a Free Key (opens a page to read) is Information blue
        self.copy = plain_pill("Copy", "Copy the fill-in, to paste into a reply")
        self.copy.clicked.connect(lambda: copy(self.code.text(), self.bot_window._say))
        use.addWidget(self.copy)
        inside.addLayout(use)
        box.addWidget(answer)
        box.addStretch(1)
        buttons = QHBoxLayout()
        from sprigcast.app.chat_bot_window import _remove_pill

        self.remove = _remove_pill("Remove", small=True)
        self.remove.clicked.connect(self._remove)
        buttons.addWidget(self.remove)
        buttons.addStretch(1)
        # (Fir) how it asks: POST and its body, extra headers, keep only the words between two marks
        self.advanced = plain_pill("Advanced", "How the Sap asks the website, and which part of the answer it keeps")
        self.advanced.clicked.connect(self._advanced)
        buttons.addWidget(self.advanced)
        from sprigcast.app.card import PILL_SHAPE

        self.apply = QPushButton(tt("Apply"))
        self.apply.setStyleSheet(PRIMARY_PILL + theme.APPLY_COLORS + PILL_SHAPE)
        self.apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply.setAutoDefault(False)
        self.apply.clicked.connect(self._apply)
        buttons.addWidget(self.apply)
        box.addLayout(buttons)
        self.editor = frame
        row.addWidget(frame, 1)
        self.fill()

    # The list ------------------------------------------------------------------------------------------------

    def saps(self) -> list[dict]:
        return list(self.bot_window.data.get("saps") or [])

    def fill(self) -> None:
        while self.rows.count() > 1:
            widget = self.rows.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        saps = self.saps()
        for sap in saps:
            self.rows.insertWidget(self.rows.count() - 1, self._card(sap))
        self.empty.setVisible(not saps)
        for part in (self.list, self.hint, self.add):  # (one Add at a time)
            part.setVisible(bool(saps))
        names = [s["name"] for s in saps]
        self.pick(self.picked if self.picked in names else (names[0] if names else None))

    def _card(self, sap: dict) -> QFrame:
        frame = card("sapCard")
        if sap["name"] == self.picked:
            frame.setStyleSheet(frame.styleSheet().replace(f"border: 1px solid {theme.EDGE}",
                                                           f"border: 1px solid {theme.ACCENT}"))
        frame.setCursor(Qt.CursorShape.PointingHandCursor)
        frame.mousePressEvent = lambda _e, n=sap["name"]: self.pick(n)
        inside = QVBoxLayout(frame)
        inside.setContentsMargins(12, 10, 12, 10)
        inside.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(sap["name"], BRIGHT))
        top.addWidget(label(self._source(sap), QUIET), 1)
        keep = dict(KEEP_FOR).get(sap.get("cache_s", 30), f"{sap.get('cache_s', 30)} s")
        from sprigcast.app.chat_bot_window import TAG_CSS

        top.addWidget(label(tr(keep), TAG_CSS))
        found = last_answer(sap)
        dot = label("●", f"color: {theme.ACCENT if found else theme.MUTED}; background: transparent;")
        dot.setToolTip(tr("Answered") if found else tr("Not asked yet: Test asks it now"))
        top.addWidget(dot)
        inside.addLayout(top)
        flow = Flow()
        if found:
            flow.set_items([self._copy_chip(sap["name"], key, value)
                            for key, value in chips_for(sap, found, CHIPS_SHOWN)])
        else:
            flow.set_items([label(tr("Press Test to see its fields."), QUIET)])
        inside.addWidget(flow)
        return frame

    def _copy_chip(self, sap_name: str, key: str, value: str) -> Chip:
        chip = Chip(key, value)
        chip.clicked.connect(lambda: copy(fill_in(sap_name, key), self.bot_window._say))
        return chip

    def _source(self, sap: dict) -> str:
        try:
            item = _sap().preset(sap.get("preset") or "")
            return item["site"]
        except (ValueError, KeyError):
            from urllib.parse import urlparse

            return urlparse(sap.get("url", "")).hostname or tr("Link")

    def _title(self, sap: dict) -> str:
        try:
            return tr(_sap().preset(sap.get("preset") or "")["label"])
        except (ValueError, KeyError):
            return sap["name"]

    # The editor ----------------------------------------------------------------------------------------------

    def _sap_named(self, name: str | None) -> dict | None:
        return next((s for s in self.saps() if s["name"] == name), None)

    def pick(self, name: str | None) -> None:
        changed = name != self.picked
        self.picked = name
        sap = self._sap_named(name)
        self.editor.setVisible(sap is not None)
        if sap is None:
            return
        self.editor_title.setText(self._title(sap))
        self.name.setText(sap["name"])
        self.url.setText(sap["url"])
        self.url.setCursorPosition(0)
        self.key.clear()
        needs = bool(sap.get("key_in"))
        self.key.setPlaceholderText(tr("Kept safely. Type a new one to change it") if sap.get("has_key")
                                    else tr("Paste the site's free key"))
        self.key_label.setVisible(needs)
        self.key_holder.setVisible(needs)
        self.get_key.setVisible(needs and bool(self._key_link(sap)))
        self.keep.setCurrentIndex(max(0, self.keep.findData(sap.get("cache_s", 30))))
        self.numbers.setCurrentIndex(max(0, self.numbers.findData(sap.get("style", "commas"))))
        if changed:
            self.answer = last_answer(sap) or {}
            self.picked_field = next(iter(short_names(sap)), None)
        self._show_answer()
        if changed:
            self.fill_cards_only()

    def fill_cards_only(self) -> None:
        """The picked card's green edge follows the pick (the cards are made again; nothing is fetched)."""
        while self.rows.count() > 1:
            widget = self.rows.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        for sap in self.saps():
            self.rows.insertWidget(self.rows.count() - 1, self._card(sap))

    def _key_link(self, sap: dict) -> str:
        try:
            return _sap().preset(sap.get("preset") or "").get("key_link", "")
        except ValueError:
            return ""

    def _open_key_page(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        link = self._key_link(self._sap_named(self.picked) or {})
        if link:
            QDesktopServices.openUrl(QUrl(link))

    def _show_answer(self) -> None:
        sap = self._sap_named(self.picked)
        if sap is None:
            return
        pairs = chips_for(sap, self.answer)
        if pairs and self.picked_field not in {k for k, _ in pairs}:
            self.picked_field = pairs[0][0]
        chips = []
        for key, value in pairs:
            chip = Chip(key, value, key == self.picked_field)
            chip.clicked.connect(lambda _c=False, k=key: self._pick_field(k))
            chips.append(chip)
        self.fields.set_items(chips or [label(tr("Press Test to ask the website and see its fields."), QUIET)])
        self.answer_tag.setText(tr("ANSWER"))
        stream = self._stream_values(sap)
        self.stream_tag.setVisible(bool(self.picked_field))
        extras = []
        for mod in ("gained", "start", "high", "low"):
            value = stream.get(mod, "")
            chip = Chip("." + mod, value or "—")
            chip.setToolTip(tr("After you go live: {what}", what=tr(MOD_WORDS[mod])))
            chip.clicked.connect(lambda _c=False, m=mod: self._pick_field(self.picked_field, m))
            extras.append(chip)
        self.extras.set_items(extras if self.picked_field else [])
        self.code.setText(fill_in(sap["name"], self.picked_field or "") if pairs else "")
        self.copy.setEnabled(bool(pairs))

    def _stream_values(self, sap: dict) -> dict[str, str]:
        """.gained / .start / .high / .low for the picked field, from the stream's snapshot (empty before Go Live)."""
        chat_sap = _sap()
        path = short_names(sap).get(self.picked_field or "", self.picked_field or "")
        key = (sap["name"], path)
        stream = chat_sap.STREAM
        start, high, low = stream.start.get(key), stream.high.get(key), stream.low.get(key)
        if start is None:
            return {}
        now = chat_sap._number(self.answer.get(path, "")) if self.answer else None
        style = sap.get("style", "commas")
        out = {"start": chat_sap.styled(start, style), "high": chat_sap.styled(high, style),
               "low": chat_sap.styled(low, style)}
        if now is not None:
            gained = now - start
            out["gained"] = ("+" if gained >= 0 else "") + chat_sap.styled(gained, style)
        return out

    def _pick_field(self, key: str | None, mod: str = "") -> None:
        sap = self._sap_named(self.picked)
        if sap is None or key is None:
            return
        self.picked_field = key
        for chip in self.fields.items:
            if isinstance(chip, Chip):
                chip.set_picked(chip.key == key)
        self.code.setText(fill_in(sap["name"], key + ("." + mod if mod else "")))
        copy(self.code.text(), self.bot_window._say)

    def _test(self) -> None:
        sap = self._sap_named(self.picked)
        if sap is None:
            return
        self.test.setEnabled(False)
        self.answer_tag.setText(tt("Asking the website…"))
        typed = self.key.text().strip()
        changed = dict(sap, url=self.url.text().strip() or sap["url"])

        def back(result, error) -> None:
            self.test.setEnabled(True)
            if error is not None or not result or result.get("error"):
                why = (result or {}).get("error") or str(error or "")
                self.answer_tag.setText(tr("ANSWER"))
                self.bot_window._say(tr("The website didn't answer: {why}", why=why or tr("try again")), warn=True)
                return
            self.answer = result["fields"]
            self._show_answer()
            self.answer_tag.setText(tr("ANSWER  ·  just now"))

        self.bot_window.run(lambda: look(changed, typed) if typed or changed["url"] != sap["url"] else look(sap["name"]),
                        back)

    def _apply(self) -> None:
        sap = self._sap_named(self.picked)
        if sap is None:
            return
        name = self.name.text().strip().lower()
        new = dict(sap, name=name, url=self.url.text().strip(), cache_s=self.keep.currentData(),
                   style=self.numbers.currentData())
        key = self.key.text().strip()
        if key:
            new["has_key"] = True
        if not self._save([new if s["name"] == sap["name"] else s for s in self.saps()]):
            return
        if key:
            _sap().save_key(name, key)
            self.key.clear()
        self.picked = name
        self.fill()
        self.bot_window._say(tr("Kept {name}.", name=name))

    def _advanced(self) -> None:
        """Method, body, headers (one "Name: value" a line) and the words to keep between, in the shared frame."""
        from sprigcast.app.mod_filter_settings import keys_popup

        sap = self._sap_named(self.picked)
        if sap is None:
            return
        values = {"method": sap.get("method", "GET"), "body": sap.get("body", ""),
                  "headers": "\n".join(f"{k}: {v}" for k, v in (sap.get("headers") or {}).items()),
                  "after": sap.get("after", ""), "before": sap.get("before", "")}
        got = keys_popup(self, tr("{name} Advanced", name=sap["name"]), "pack:link", values,
                         (("How It Asks", ("method", "body", "headers")), ("What It Keeps", ("after", "before"))),
                         {"method": "Method", "body": "Body", "headers": "Headers", "after": "Starts After",
                          "before": "Stops Before"},
                         choices={"method": tuple((m, m) for m in _sap().METHODS)},
                         extra={"pick_pills": ("method",), "long_text": ("body", "headers"),
                                "shows_when": {"body": ("method", ("POST",))},
                                "longest": {"after": 100, "before": 100},
                                "placeholders": {"headers": "Accept: application/json", "body": '{"user": "{user}"}',
                                                 "after": "Words before the part you want",
                                                 "before": "Words after it"}})
        if got is None:
            return
        v, _on = got
        headers = {}
        for line in str(v["headers"]).splitlines():
            name, sep, value = line.partition(":")
            if sep and name.strip() and value.strip():
                headers[name.strip()] = value.strip()
        new = dict(sap, method=v["method"], body=str(v["body"]), headers=headers, after=str(v["after"]),
                   before=str(v["before"]))
        if self._save([new if s["name"] == sap["name"] else s for s in self.saps()]):
            self.bot_window._say(tr("Kept {name}.", name=sap["name"]))

    def _remove(self) -> None:
        name = self.picked
        if name is None:
            return
        if self._save([s for s in self.saps() if s["name"] != name]):
            self.picked = None
            self.fill()
            self.bot_window._say(tr("Removed {name}. Replies using it show their fallback text.", name=name))

    def _save(self, saps: list[dict]) -> bool:
        try:
            self.bot_window.data = _bot().save({**self.bot_window.data, "saps": saps})
        except ValueError as exc:
            self.bot_window._say(str(exc), warn=True)
            return False
        return True

    def add_sap(self) -> None:
        dialog = AddSapDialog(self.bot_window, self.bot_window.run, taken={s["name"] for s in self.saps()})
        if modal(dialog) and dialog.made is not None:
            sap, key = dialog.made
            if self._save([*self.saps(), sap]):
                if key:
                    _sap().save_key(sap["name"], key)
                self.picked = sap["name"]
                self.answer = dialog.answer
                self.picked_field = dialog.picked_field
                self.fill()
                self.bot_window._say(tr("Added {name}. Copy its fill-in into any reply.", name=sap["name"]))


MOD_WORDS = {"gained": "how much it changed since you went live", "start": "what it was when you went live",
             "high": "the most it's been this stream", "low": "the least it's been this stream"}


def _bot():
    from sprigcast import chat_bot

    return chat_bot


class Tile(QFrame):
    """A ready-made Sap's tile: its icon, name and what it gives; the picked one has the green edge. (A QFrame:
    the app's button style keeps buttons one line tall.)"""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("sapTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumSize(140, 96)
        self.setChecked(False)

    def setChecked(self, on: bool) -> None:  # noqa: N802
        self.checked = on
        self.setStyleSheet(
            f"#sapTile {{ background: {theme.RAISED if on else theme.CHROME}; border-radius: 14px;"
            f" border: {2 if on else 1}px solid {theme.ACCENT if on else theme.EDGE}; }}"
            f"#sapTile:hover {{ border-color: {theme.ACCENT if on else theme.EDGE_STRONG}; }}")

    def isChecked(self) -> bool:  # noqa: N802
        return self.checked

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit()
            return
        super().keyPressEvent(event)


class AddSapDialog(CardDialog):
    """Add a Sap: 1 pick one or paste a link, 2 tell it who (or the link), 3 tap a field."""

    def __init__(self, parent, run, taken: set[str] | None = None):
        super().__init__(tr("Add a Sap"), parent, width=700)
        self.run = run
        self.taken = taken or set()
        self.kind: str = ""
        self.made: tuple[dict, str] | None = None
        self.answer: dict[str, str] = {}
        self.picked_field: str | None = None
        self.body.addWidget(self._step("1", "Pick one, or paste a link"))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.tiles: dict[str, Tile] = {}
        items = [(p["preset"], p["label"]) for p in _sap().PRESETS] + [(LINK, "Paste a Link")]
        for i, (key, words) in enumerate(items):
            tile = self._tile(key, words)
            grid.addWidget(tile, i // 4, i % 4)
            self.tiles[key] = tile
        self.body.addLayout(grid)

        self.who_step = self._step("2", "Tell it who")
        self.body.addWidget(self.who_step)
        self.asks_box = QGridLayout()
        self.asks_box.setHorizontalSpacing(10)
        self.asks_box.setVerticalSpacing(8)
        self.body.addLayout(self.asks_box)
        self.ask_fields: dict[str, QLineEdit] = {}
        self.link = field(placeholder="https://")
        self.link_row = QWidget()
        self.link_row.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self.link_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.link, 1)
        self.body.addWidget(self.link_row)
        self.link_hint = label(tr("{user}, {target} and {args} work inside the link. Pasted ${customapi.…} and "
                                  "$(urlfetch …) work as they are."), QUIET, wrap=True)
        self.body.addWidget(self.link_hint)
        self.key = field(secret=True, placeholder="Paste the site's free key")
        self.key_row = QWidget()
        self.key_row.setStyleSheet("background: transparent;")
        krow = QHBoxLayout(self.key_row)
        krow.setContentsMargins(0, 0, 0, 0)
        krow.setSpacing(8)
        krow.addWidget(self.key, 1)
        self.get_key = pill("Get a Free Key", theme.INFO_COLORS, "Opens the site's page for a free key")
        self.get_key.clicked.connect(self._open_key_page)
        krow.addWidget(self.get_key)
        self.key_label = QLabel(tt("Free Key"))
        self.key_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        self.body.addWidget(self.key_label)
        self.body.addWidget(self.key_row)
        look_row = QHBoxLayout()
        look_row.addStretch(1)
        self.look = pill("Ask", theme.APPLY_COLORS, "Ask the website once and show its answer")  # (Petal) tries the link: sky
        self.look.clicked.connect(self._look)
        look_row.addWidget(self.look)
        self.body.addLayout(look_row)

        self.tap_step = self._step("3", "Click a field")
        self.body.addWidget(self.tap_step)
        self.answer_card = card("sapAnswer")
        inside = QVBoxLayout(self.answer_card)
        inside.setContentsMargins(12, 10, 12, 10)
        inside.setSpacing(8)
        self.answer_tag = label(tt("The website's answer · Tap what you want"), TAG_WORDS)  # (0.8 flat) Title Case
        inside.addWidget(self.answer_tag)
        self.fields = Flow()
        inside.addWidget(self.fields)
        use = QHBoxLayout()
        use.setSpacing(8)
        use.addWidget(label(tt("Name"), f"color: {theme.LABEL}; font-weight: 700; background: transparent;"))
        self.name = field(placeholder="apex")
        self.name.setMaxLength(20)
        self.name.setFixedWidth(130)
        self.name.textChanged.connect(self._show_code)
        use.addWidget(self.name)
        self.code = field()
        self.code.setReadOnly(True)
        use.addWidget(self.code, 1)
        inside.addLayout(use)
        self.sees = label("", BRIGHT.replace("14px", "13px"), wrap=True)
        inside.addWidget(self.sees)
        self.body.addWidget(self.answer_card)
        self.problem = label("", f"color: {theme.WARN}; font-weight: 700; background: transparent;", wrap=True)
        self.problem.hide()
        self.body.addWidget(self.problem)
        self.go_flat(("star", "amber"))  # (0.8 flat, Hemlock 12-25)
        self.ok = self.add_buttons("Add Sap")
        self.ok.clicked.connect(self._make)
        self.pick_kind(_sap().PRESETS[0]["preset"])

    def _step(self, num: str, words: str) -> QLabel:
        """(0.8 flat, Hemlock 12-25) a step is a tinted bar edge to edge: its number, then its name in Title Case."""
        bar = label(f"{num}   {tt(words)}", f"QLabel#flatBar {{ background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT};"
                                            f" font-weight: 800; padding: 8px 24px; border: none;"
                                            f" border-top: 1px solid {theme.PANE_LINE};"
                                            f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        bar.setObjectName("flatBar")
        return bar

    def _tile(self, key: str, words: str) -> "Tile":
        from sprigcast.app import icons

        icon, colour, sub = TILE_LOOK.get(key, ("globe", "#2fb8ab", "any website"))
        tile = Tile()
        tile.setAccessibleName(tr(words))
        inside = QVBoxLayout(tile)
        inside.setContentsMargins(10, 10, 10, 8)
        inside.setSpacing(2)
        mark = QLabel()
        mark.setPixmap(icons.icon("pack:" + icon, colour, 26).pixmap(26, 26))
        mark.setStyleSheet("background: transparent;")
        mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        inside.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        for text, css in ((tt(words), BRIGHT.replace("14px", "13px")), (tr(sub), QUIET.replace("12px", "11px"))):
            line = label(text, css)
            line.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            inside.addWidget(line)
        tile.clicked.connect(lambda k=key: self.pick_kind(k))
        return tile

    def pick_kind(self, key: str) -> None:
        self.kind = key
        for name, tile in self.tiles.items():
            tile.setChecked(name == key)
        _clear(self.asks_box)
        self.ask_fields = {}
        link = key == LINK
        self.who_step.setText(f"2   {tt('Paste the link' if link else 'Tell it who')}")
        self.link_row.setVisible(link)
        self.link_hint.setVisible(link)
        needs_key = False
        if not link:
            item = _sap().preset(key)
            for i, (ask, words) in enumerate(item["asks"].items()):
                box = field(placeholder=words)
                self.ask_fields[ask] = box
                self.asks_box.addLayout(column(words, box), i // 3, i % 3)
            needs_key = bool(item.get("needs_key"))
            self.get_key.setVisible(bool(item.get("key_link")))
            name = item["preset"]
            n = 2
            while name in self.taken:
                name, n = f"{item['preset']}{n}", n + 1
            self.name.setText(name)
        else:
            self.name.setText("")
        self.needs_key = needs_key
        self.key_label.setVisible(needs_key)
        self.key_row.setVisible(needs_key)
        self.answer = {}
        self.picked_field = None
        self._show_fields()

    def _open_key_page(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if self.kind != LINK:
            link = _sap().preset(self.kind).get("key_link")
            if link:
                QDesktopServices.openUrl(QUrl(link))

    def sap(self) -> dict:
        """The Sap as typed so far (not saved)."""
        chat_sap = _sap()
        name = self.name.text().strip().lower() or (self.kind if self.kind != LINK else "")
        if self.kind == LINK:
            return chat_sap.clean_one({"name": name or "link", "url": chat_sap.convert(self.link.text().strip())
                                       .removeprefix("{sap:").removesuffix("}"), "style": "commas"})
        answers = {ask: box.text() for ask, box in self.ask_fields.items()}
        return chat_sap.from_preset(self.kind, name, answers)

    def _say_problem(self, words: str) -> None:
        self.problem.setText(words)
        self.problem.setVisible(bool(words))

    def _look(self) -> None:
        try:
            sap = self.sap()
        except ValueError as exc:
            self._say_problem(str(exc))
            return
        if self.kind != LINK and any(not box.text().strip() for box in self.ask_fields.values()):
            self._say_problem(tr("Fill in every box first."))
            return
        self._say_problem("")
        self.look.setEnabled(False)
        self.answer_tag.setText(tt("Asking the website…"))
        key = self.key.text().strip()

        def back(result, error) -> None:
            self.look.setEnabled(True)
            self.answer_tag.setText(tt("The website's answer · Tap what you want"))
            why = (result or {}).get("error") if error is None else str(error)
            if why or not result:
                self._say_problem(tr("The website didn't answer: {why}", why=why or tr("try again")))
                return
            self.answer = result["fields"]
            self._show_fields()

        self.run(lambda: look(sap, key), back)

    def _show_fields(self) -> None:
        sap = {"preset": self.kind if self.kind != LINK else ""}
        pairs = chips_for(sap, self.answer)
        if pairs and self.picked_field not in {k for k, _ in pairs}:
            self.picked_field = pairs[0][0]
        chips = []
        for key, value in pairs:
            chip = Chip(key, value, key == self.picked_field)
            chip.clicked.connect(lambda _c=False, k=key: self._tap(k))
            chips.append(chip)
        self.fields.set_items(chips or [label(tr("Press Ask to see what the website answers."), QUIET)])
        self._show_code()

    def _tap(self, key: str) -> None:
        self.picked_field = key
        for chip in self.fields.items:
            if isinstance(chip, Chip):
                chip.set_picked(chip.key == key)
        self._show_code()

    def _show_code(self) -> None:
        name = self.name.text().strip().lower()
        has = bool(self.answer) and self.picked_field is not None
        self.code.setText(fill_in(name, self.picked_field or "") if has and name else "")
        value = dict(chips_for({"preset": self.kind if self.kind != LINK else ""}, self.answer)).get(
            self.picked_field or "", "")
        self.sees.setText(tr("Chat would see: {value}", value=value) if has else "")
        self.sees.setVisible(has)

    def _make(self) -> None:
        name = self.name.text().strip().lower()
        chat_sap = _sap()
        if not chat_sap.NAME_RE.match(name):
            self._say_problem(tr("A name is 1 to 20 small letters, numbers or _, like apex."))
            return
        if name in self.taken:
            self._say_problem(tr("You already have a Sap called {name}.", name=name))
            return
        try:
            sap = self.sap()
        except ValueError as exc:
            self._say_problem(str(exc))
            return
        key = self.key.text().strip() if self.needs_key else ""
        sap["has_key"] = bool(key) and bool(sap.get("key_in"))
        self.made = (sap, key)
        self.accept()


def _clear(layout) -> None:
    """Empty a layout, nested layouts too, hiding each widget at once (deleteLater waits for the event loop)."""
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def insert_menu(button: QPushButton, saps: Callable[[], list[dict]], put: Callable[[str], None],
                add: Callable[[], None] | None = None) -> None:
    """Insert Sap in Write Replies: each Sap's fields from its last answer (never fetches), then New Sap… and a
    quick link. Filled as it opens, so it shows the Saps as they are now."""
    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("", button)

    def fill() -> None:
        menu.clear()
        for sap in saps():
            found = last_answer(sap) or {}
            pairs = chips_for(sap, found, CHIPS_SHOWN) or [(k, "") for k in short_names(sap)] or [("", "")]
            for key, value in pairs:
                text = fill_in(sap["name"], key)
                action = menu.addAction(f"{sap['name']}{'.' + key if key else ''}    {value}".rstrip())
                action.triggered.connect(lambda _c=False, t=text: put(t))
        if menu.actions():
            menu.addSeparator()
        if add is not None:
            menu.addAction(tt("New Sap…")).triggered.connect(add)
        menu.addAction(tr("Paste a link: {sap:https://…}")).triggered.connect(lambda: put("{sap:https://}"))

    menu.aboutToShow.connect(fill)
    button.setMenu(menu)


def insert_button(saps: Callable[[], list[dict]], put: Callable[[str], None],
                  add: Callable[[], None] | None = None) -> QPushButton:
    button = plain_pill("Insert Sap", "Put in live data from a website: one of your Saps' fields")
    button.setStyleSheet(button.styleSheet() + "QPushButton::menu-indicator { width: 0; }")
    button.setAccessibleName(tr("Insert Sap"))
    insert_menu(button, saps, put, add)
    return button
