"""Help → Search Help (A3): type a few words, pick a page, read it here; Go There opens the place it talks about,
Read Online the same page on the website. Offline: help_search reads the help files shipped with SprigCast."""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTextBrowser,
    QWidget,
)

from sprigcast.app import help_search, pop_look, theme
from sprigcast.app.card import CardDialog, section
from sprigcast.core.lang import tr, tt

LIST_W = 300
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
TYPED_MS = 120  # search once typing pauses


def _go_words(opens: str) -> str:
    kind, _, where = opens.partition(":")
    if kind == "settings":
        return tr("Open Settings → {tab}", tab=tr(where))
    if kind == "screen":
        return tr("Go to Live") if where == "live" else tr("Go to Build")
    return tr("Open It")


TITLE_ROLE = Qt.ItemDataRole.UserRole + 1
SUMMARY_ROLE = Qt.ItemDataRole.UserRole + 2


class _PageLine(QStyledItemDelegate):
    """(Petal 12-25) a found page: its title in bold over its summary, so the two don't run together."""

    PAD = (24, 10, 14, 10)  # left, top, right, bottom, as the list's rows

    def _fonts(self, option):
        bold = QFont(option.font)
        bold.setWeight(QFont.Weight.Bold)
        return bold, QFont(option.font)

    def _room(self, option) -> int:
        view = self.parent()
        width = view.viewport().width() if view is not None else option.rect.width()
        return max(60, width - self.PAD[0] - self.PAD[2])

    def sizeHint(self, option, index):  # noqa: N802
        bold, plain = self._fonts(option)
        room = self._room(option)
        flags = int(Qt.TextFlag.TextWordWrap)
        high = QFontMetrics(bold).boundingRect(0, 0, room, 10000, flags, index.data(TITLE_ROLE) or "").height()
        summary = index.data(SUMMARY_ROLE) or ""
        if summary:
            high += 2 + QFontMetrics(plain).boundingRect(0, 0, room, 10000, flags, summary).height()
        return QSize(room + self.PAD[0] + self.PAD[2], high + self.PAD[1] + self.PAD[3])

    def paint(self, painter, option, index) -> None:
        options = QStyleOptionViewItem(option)
        self.initStyleOption(options, index)
        options.text = ""
        widget = option.widget
        (widget.style() if widget is not None else QApplication.style()).drawControl(
            QStyle.ControlElement.CE_ItemViewItem, options, painter, widget)
        picked = bool(option.state & QStyle.StateFlag.State_Selected)
        bold, plain = self._fonts(option)
        room = self._room(option)
        left, top = option.rect.left() + self.PAD[0], option.rect.top() + self.PAD[1]
        flags = int(Qt.TextFlag.TextWordWrap)
        painter.save()
        painter.setPen(QColor(theme.PICK_TEXT if picked else theme.TEXT_BRIGHT))
        painter.setFont(bold)
        title = index.data(TITLE_ROLE) or ""
        box = QFontMetrics(bold).boundingRect(0, 0, room, 10000, flags, title)
        painter.drawText(QRect(left, top, room, box.height()), flags, title)
        summary = index.data(SUMMARY_ROLE) or ""
        if summary:
            painter.setFont(plain)
            painter.setPen(QColor(theme.PICK_TEXT if picked else theme.LABEL))
            under = top + box.height() + 2
            painter.drawText(QRect(left, under, room, option.rect.bottom() - under), flags, summary)
        painter.restore()


class HelpWindow(CardDialog):
    over_popup = False  # opened from a modal pop-up (open_help): no Go There

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("Search Help"), parent, width=860)
        self.setModal(False)
        from sprigcast.app.sound_pickers import search_field

        self.search = search_field(tr("Search help: bloom, mic, record, OBS…"))
        self.search.textChanged.connect(lambda *_: self._typed.start())
        self.body.addWidget(self.search)
        self._typed = QTimer(self, singleShot=True, interval=TYPED_MS)
        self._typed.timeout.connect(self._find)

        row = QHBoxLayout()
        row.setSpacing(14)
        self.body.addLayout(row, 1)
        self.results = QListWidget()
        self.results.setFixedWidth(LIST_W)
        self.results.setMinimumHeight(380)
        self.results.setWordWrap(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setStyleSheet(
            f"QListWidget {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 12px;"
            f" padding: 6px; color: {theme.TEXT_BRIGHT}; }}"
            "QListWidget::item { border-radius: 9px; padding: 8px 10px; margin: 1px 0; }"
            f"QListWidget::item:hover {{ background: {theme.RAISED}; }}"
            f"QListWidget::item:selected {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT}; }}")
        self.results.currentItemChanged.connect(lambda *_: self._show())
        row.addWidget(self.results)

        frame, page = section("")
        row.addWidget(frame, 1)
        self.reader = QTextBrowser()
        self.reader.setOpenExternalLinks(True)
        self.reader.setMinimumHeight(330)
        self.reader.setStyleSheet(f"QTextBrowser {{ background: transparent; border: none; color: {theme.TEXT_BRIGHT};"
                                  " font-size: 14px; }")
        page.addWidget(self.reader, 1)
        buttons = QHBoxLayout()
        self.go = pop_look.button("Go There", theme.button_style(12, "6px 16px") + theme.APPLY_COLORS)
        self.go.clicked.connect(self._go_there)
        self.online = pop_look.button("Read Online", theme.button_style(12, "6px 16px"))
        self.online.clicked.connect(self._read_online)
        buttons.addWidget(self.go)
        buttons.addWidget(self.online)
        buttons.addStretch(1)
        page.addLayout(buttons)
        self.none = pop_look.text("Nothing found. Try another word, or ask on Discord (Help → Get Help on Discord).",
                                  pop_look.NOTE)
        self.none.setWordWrap(True)
        self.none.hide()
        page.insertWidget(0, self.none)
        # (0.8 flat, Hemlock 12-25) search under the head bar, results list on the left edge, the page on the pane
        self.go_flat(("search", "blue"))
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.results.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; border-right: 1px solid {theme.PANE_LINE};"
            f" border-top: 1px solid {theme.PANE_LINE}; border-radius: 0px; padding: 0px; color: {theme.TEXT_BRIGHT}; }}"
            f"QListWidget::item {{ border: none; border-bottom: 1px solid {theme.PANE_LINE}; border-radius: 0px;"
            " padding: 10px 14px 10px 24px; margin: 0px; }"
            f"QListWidget::item:hover {{ background: {theme.RAISED}; }}"
            f"QListWidget::item:selected {{ background: {theme.pick_fill()}; color: {theme.PICK_TEXT}; }}" + theme.SCROLL_BARS)
        frame.setStyleSheet(f"#{frame.objectName()} {{ background: transparent; border: none;"
                            f" border-top: 1px solid {theme.PANE_LINE}; border-radius: 0px; }}")
        self.search.setContentsMargins(0, 0, 0, 0)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.removeWidget(self.search)
        holder = QHBoxLayout()
        holder.setContentsMargins(24, 12, 20, 12)
        holder.addWidget(self.search)
        self.body.insertLayout(0, holder)
        self.add_buttons("Done", None, close=True)
        for at, button in enumerate((self.online, self.go)):  # (Petal 12-25) in the foot bar, left of Done
            buttons.removeWidget(button)
            self.button_row.insertWidget(at, button)
        self.results.setItemDelegate(_PageLine(self.results))
        self._find()
        self.search.setFocus()

    def _find(self) -> None:
        found = help_search.index().search(self.search.text())
        self.results.clear()
        for page in found:
            item = QListWidgetItem(f"{page.title}\n{page.summary}" if page.summary else page.title)
            item.setData(TITLE_ROLE, page.title)
            item.setData(SUMMARY_ROLE, page.summary or "")
            item.setData(Qt.ItemDataRole.UserRole, page.slug)
            item.setToolTip(page.summary)
            self.results.addItem(item)
        self.none.setVisible(not found and bool(self.search.text().strip()))
        self.results.setVisible(bool(found))
        if found:
            self.results.setCurrentRow(0)
        else:
            self._show()

    def page(self) -> help_search.Page | None:
        item = self.results.currentItem()
        slug = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return next((p for p in help_search.index().pages if p.slug == slug), None)

    def _show(self) -> None:
        page = self.page()
        body = IMAGE.sub("", page.body) if page is not None else ""  # pictures live on the website only
        self.reader.setMarkdown(f"# {page.title}\n\n{body}" if page is not None else "")
        self.go.setVisible(page is not None and bool(page.opens) and not getattr(self, "over_popup", False))
        if page is not None and page.opens:
            self.go.setText(_go_words(page.opens))
        self.online.setVisible(page is not None)

    def _go_there(self) -> None:
        page, window = self.page(), self.parent()
        if page is None or window is None:
            return
        kind, _, where = page.opens.partition(":")
        if kind == "settings" and hasattr(window, "_open_settings"):
            window._open_settings(where or "General")
        elif kind == "screen" and hasattr(window, "_set_mode"):
            window._set_mode("live" if where == "live" else "build")
        elif kind == "tool":
            opener = {"rewards": "open_rewards", "chat-bot": "open_chat_bot", "audio-split": "open_audio_split", "sound": "open_sound",
                      "optimize": "open_optimizer", "garden-check": "_open_garden_check",
                      "loudness": "open_loudness", "ai": "open_ai", "lights": "open_lights"}.get(where)  # open_ai: Tools > AI (0.7)
            if opener and hasattr(window, opener):
                getattr(window, opener)()

    def _read_online(self) -> None:
        page = self.page()
        if page is not None:
            QDesktopServices.openUrl(QUrl(page.url))


def open_help(window, words: str = "", slug: str = "") -> HelpWindow:
    """Help → Search Help: one window, left open beside the app (not modal).

    (user 2026-12-21, 0.7 build 1 "pressing read setup guide does nothing it blinks") opened from inside a modal
    pop-up (Tools > AI), a help window owned by the main window is blocked behind it: the pop-up only blinks.
    Then the help window belongs to that pop-up, so it opens on top and takes clicks; Go There hides there
    (the pop-up being read about is already open)."""
    from PySide6.QtWidgets import QApplication

    over = QApplication.activeModalWidget()
    owner = over if over is not None and over is not window and not isinstance(over, HelpWindow) else window
    card = getattr(owner, "_help_window", None)
    if card is None:
        card = owner._help_window = HelpWindow(owner)
        card.over_popup = owner is not window
        card._show()
    if words:
        card.search.setText(words)
    if slug:  # that page picked (a search word alone can rank another page first)
        card._typed.stop()
        card._find()
        for row in range(card.results.count()):
            if card.results.item(row).data(Qt.ItemDataRole.UserRole) == slug:
                card.results.setCurrentRow(row)
                break
    card.show()
    card.raise_()
    card.activateWindow()
    return card
