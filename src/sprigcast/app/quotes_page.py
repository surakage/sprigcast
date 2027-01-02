"""Chat Bot > Quotes (user 2026-12-21: "add a quote database to store quotes and read quotes").

The quote book itself is Fir's sprigcast.chat_quotes (a small SQLite file on this computer); this page only reads
and changes it, each call on a worker with its answer back here. Left: the book, newest first, with a search
(words or #12), 50 at a time and Show More. Right: Add a Quote (or Change Quote #n while one is being edited), the
chat commands, and Back Up. A quote keeps its number for good, so deleting #3 never renames #4.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import a11y
from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

PAGE = 50  # quotes read at a time (Show More reads the next)
SEARCH_WAIT_MS = 250  # after the last key typed in Search
COMMANDS = (("!quote", "A random quote"), ("!quote 12", "Quote #12"), ("!quote cake", "A random quote with \"cake\""),
            ("!addquote words", "Mods: saves a quote"),
            ("!editquote 12 words", "Mods: changes it"), ("!subquote 12", "Mods: deletes it"))


def _book():
    from sprigcast import chat_quotes

    return chat_quotes


def _game_now() -> str:
    """The game the stream is playing now, if a signed-in place says (for a new quote's Game box)."""
    try:
        from sprigcast import chat_bot

        for place in ("twitch", "youtube", "kick"):
            game = chat_bot._info(place, "game")
            if game:
                return str(game)
    except Exception:  # noqa: BLE001 (not signed in, not live: the box just starts empty)
        pass
    return ""


class QuotesPage(QWidget):
    def __init__(self, say=None, run=None, parent: QWidget | None = None):
        from sprigcast.app.card import PRIMARY_PILL, section
        from sprigcast.app.chat_bot_window import NAME_CSS, QUIET, SMALL_PILL, _line, _scroller
        from sprigcast.app.rewards_window import TEXT_BOX, _Runner, _tile_button

        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self.say = say or (lambda *_a, **_k: None)
        self.run = run or _Runner(self)
        self._quiet, self._name_css, self._tile = QUIET, NAME_CSS, _tile_button
        self.editing: int | None = None  # the quote number being changed, None while adding
        self.shown: list[dict[str, Any]] = []
        self.total = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        # Left: the book ---------------------------------------------------------------------------------------
        frame, box = section("", 10)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel(tt("Quote Book"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        self.count = QLabel()
        self.count.setStyleSheet(QUIET)
        top.addWidget(self.count)
        box.addLayout(top)
        self.search = _line("Search words, a game, a name or #12")
        self.search.setClearButtonEnabled(True)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.textChanged.connect(lambda _t: self._search_later.start())
        box.addWidget(self.search)
        self._search_later = QTimer(self)
        self._search_later.setSingleShot(True)
        self._search_later.setInterval(SEARCH_WAIT_MS)
        self._search_later.timeout.connect(self.fill)
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(self.empty)
        inner = QWidget()
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.more = QPushButton(tt("Show More"))
        self.more.setStyleSheet(theme.button_style(16, "6px 20px") + SMALL_PILL)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setAutoDefault(False)
        self.more.clicked.connect(lambda: self.fill(more=True))
        self.rows.addWidget(self.more, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows.addStretch(1)
        box.addWidget(_scroller(inner), 1)
        row.addWidget(frame, 6)

        # Right: add or change, the commands, back up ----------------------------------------------------------
        side = QVBoxLayout()
        side.setSpacing(16)
        frame, box = section("", 8)
        self.form_title = QLabel()
        self.form_title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; "
                                      f"font-size: {theme.SECTION_TITLE_PX}px; background: transparent;")
        box.addWidget(self.form_title)
        self.words = QPlainTextEdit()
        self.words.setStyleSheet(TEXT_BOX + theme.SCROLL_BARS)
        self.words.setFixedHeight(76)
        self.words.setTabChangesFocus(True)
        self.words.setPlaceholderText(tr("What was said"))
        self.words.textChanged.connect(self._limit_words)
        box.addWidget(self.words)
        game = QHBoxLayout()
        game.setSpacing(8)
        label = QLabel(tt("Game"))
        label.setStyleSheet(QUIET)
        game.addWidget(label)
        self.game = _line("Optional")
        self.game.setMaxLength(80)
        game.addWidget(self.game, 1)
        box.addLayout(game)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.save = QPushButton()
        self.save.setStyleSheet(PRIMARY_PILL + theme.SAVE_COLORS + SMALL_PILL)
        self.save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save.setAutoDefault(False)
        self.save.clicked.connect(self._save)
        buttons.addWidget(self.save)
        self.cancel = QPushButton(tt("Cancel"))
        self.cancel.setStyleSheet(PRIMARY_PILL + theme.CANCEL_COLORS + SMALL_PILL)
        self.cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.stop_editing)
        buttons.addWidget(self.cancel)
        buttons.addStretch(1)
        box.addLayout(buttons)
        side.addWidget(frame)

        frame, box = section(tt("In Chat"), 6)
        for typed, does in COMMANDS:
            line = QHBoxLayout()
            line.setSpacing(10)
            name = QLabel(typed)
            name.setStyleSheet(NAME_CSS)
            line.addWidget(name)
            what = QLabel(tr(does))
            what.setStyleSheet(QUIET)
            line.addWidget(what, 1)
            box.addLayout(line)
        note = QLabel(tr("Add these from Ready-Made on the Commands tab."))
        note.setWordWrap(True)
        note.setStyleSheet(QUIET)
        box.addWidget(note)
        side.addWidget(frame)

        frame, box = section(tt("Back Up"), 6)
        about = QLabel(tr("Your quotes stay on this computer. Save a copy to keep them safe."))
        about.setWordWrap(True)
        about.setStyleSheet(QUIET)
        box.addWidget(about)
        self.back_up = QPushButton(tt("Back Up Quotes"))
        self.back_up.setStyleSheet(theme.button_style(16, "6px 20px") + SMALL_PILL)
        self.back_up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_up.setAutoDefault(False)
        self.back_up.clicked.connect(self._back_up)
        box.addWidget(self.back_up, 0, Qt.AlignmentFlag.AlignLeft)
        side.addWidget(frame)
        side.addStretch(1)
        row.addLayout(side, 5)
        self.stop_editing()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.fill()

    # The book -----------------------------------------------------------------------------------------------

    def fill(self, more: bool = False) -> None:
        """Read the book again (Search, a change), or the next 50 (Show More)."""
        search, offset = self.search.text().strip(), len(self.shown) if more else 0
        self.run(lambda: _book().listing(search=search, offset=offset, limit=PAGE),
                 lambda found, error: self._filled(found, error, more))

    def _filled(self, found: dict | None, error: Exception | None, more: bool) -> None:
        if error is not None or found is None:
            self.say(tr("Couldn't read the quote book: {why}", why=str(error or "")), True)
            return
        quotes = list(found.get("quotes") or [])
        if not more:
            self._clear_rows()
            self.shown = []
        for quote in quotes:
            self.rows.insertWidget(self.rows.indexOf(self.more), self._row(quote))
        self.shown += quotes
        self.total, everything = int(found.get("total") or 0), int(found.get("all") or 0)
        searching = bool(self.search.text().strip())
        self.count.setText(tr("{shown} of {all}", shown=f"{self.total:,}", all=f"{everything:,}") if searching
                           else tr("{count} quotes", count=f"{everything:,}") if everything != 1 else tr("1 quote"))
        self.empty.setText(tr("No quotes match that.") if searching else
                           tr("No quotes yet. Add one here, or a mod types !addquote in chat."))
        self.empty.setVisible(not self.shown)
        self.more.setVisible(len(self.shown) < self.total)
        self.back_up.setEnabled(everything > 0)

    def _clear_rows(self) -> None:
        for i in reversed(range(self.rows.count())):
            widget = self.rows.itemAt(i).widget()
            if widget is not None and widget is not self.more:
                self.rows.takeAt(i)
                widget.deleteLater()

    def _row(self, quote: dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setObjectName("quoteRow")
        edge = theme.ACCENT if quote.get("id") == self.editing else theme.EDGE
        card.setStyleSheet(f"#quoteRow {{ background: {theme.CHROME}; border: 1px solid {edge}; border-radius: 10px; }}")
        card.setProperty("quote", quote.get("id"))
        line = QHBoxLayout(card)
        line.setContentsMargins(12, 8, 8, 8)
        line.setSpacing(10)
        number = QLabel(f"#{quote.get('id')}")
        number.setStyleSheet(self._name_css + f"color: {theme.ACCENT};")
        number.setAlignment(Qt.AlignmentFlag.AlignTop)
        line.addWidget(number)
        words = QVBoxLayout()
        words.setSpacing(2)
        said = QLabel(f"“{quote.get('text', '')}”")
        said.setWordWrap(True)
        said.setTextFormat(Qt.TextFormat.PlainText)
        said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        said.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        words.addWidget(said)
        about = [str(quote.get(k) or "") for k in ("game", "at")]
        if quote.get("addedBy"):
            about.append(tr("added by {name}", name=quote["addedBy"]))
        small = QLabel(" · ".join(a for a in about if a))
        small.setWordWrap(True)
        small.setTextFormat(Qt.TextFormat.PlainText)
        small.setStyleSheet(self._quiet)
        small.setVisible(bool(small.text()))
        words.addWidget(small)
        line.addLayout(words, 1)
        number_ = int(quote.get("id") or 0)
        change = self._tile("edit", theme.TOOL_TILES["edit"], tr("Change this quote"), tr("Change"))
        change.clicked.connect(lambda _=False, q=dict(quote): self.start_editing(q))
        line.addWidget(change, 0, Qt.AlignmentFlag.AlignTop)
        remove = self._tile("trash", "red", tr("Delete this quote"), tr("Delete"))
        remove.clicked.connect(lambda _=False, n=number_: self._delete(n))
        line.addWidget(remove, 0, Qt.AlignmentFlag.AlignTop)
        return card

    # Add or change ------------------------------------------------------------------------------------------

    def start_editing(self, quote: dict[str, Any]) -> None:
        self.editing = int(quote.get("id") or 0)
        self.form_title.setText(tr("Change Quote #{n}", n=self.editing))
        self.words.setPlainText(str(quote.get("text") or ""))
        self.game.setText(str(quote.get("game") or ""))
        self.save.setText(tt("Save"))
        self.cancel.show()
        self._mark_rows()
        self.words.setFocus()

    def stop_editing(self) -> None:
        self.editing = None
        self.form_title.setText(tt("Add a Quote"))
        self.words.clear()
        self.game.setText(_game_now())
        self.save.setText(tt("Add"))
        self.cancel.hide()
        self._mark_rows()

    def _mark_rows(self) -> None:
        for i in range(self.rows.count()):
            widget = self.rows.itemAt(i).widget()
            if isinstance(widget, QFrame) and widget.property("quote") is not None:
                edge = theme.ACCENT if widget.property("quote") == self.editing else theme.EDGE
                widget.setStyleSheet(f"#quoteRow {{ background: {theme.CHROME}; border: 1px solid {edge};"
                                     " border-radius: 10px; }")

    def _limit_words(self) -> None:
        most = _book().QUOTE_MAX
        text = self.words.toPlainText()
        if len(text) > most:
            self.words.blockSignals(True)
            self.words.setPlainText(text[:most])
            self.words.blockSignals(False)
            cursor = self.words.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.words.setTextCursor(cursor)

    def _save(self) -> None:
        text, game, number = self.words.toPlainText().strip(), self.game.text().strip(), self.editing
        if number is None:
            job = lambda: _book().add(text, added_by="", platform="", game=game)  # noqa: E731
        else:
            job = lambda: _book().edit(number, text=text, game=game)  # noqa: E731

        def back(row: dict | None, error: Exception | None) -> None:
            if error is not None:
                self.say(str(error) if isinstance(error, ValueError) else
                         tr("Couldn't save the quote: {why}", why=str(error)), True)
                return
            self.say(tr("Quote #{n} added.", n=row["id"]) if number is None else
                     tr("Quote #{n} saved.", n=row["id"]))
            self.stop_editing()
            self.fill()

        self.run(job, back)

    def _delete(self, number: int) -> None:
        from sprigcast.app.message import confirm

        if not confirm(self, tr("Delete quote #{n}?", n=number),
                       tr("It's gone for good. The other quotes keep their numbers."), tr("Delete"), tr("Keep"),
                       danger=True, log_as="quotes: delete"):
            return

        def back(gone: bool | None, error: Exception | None) -> None:
            if error is not None:
                self.say(tr("Couldn't delete the quote: {why}", why=str(error)), True)
                return
            if self.editing == number:
                self.stop_editing()
            self.say(tr("Quote #{n} deleted.", n=number) if gone else tr("There's no quote #{n}.", n=number))
            self.fill()

        self.run(lambda: _book().delete(number), back)

    # Back up ------------------------------------------------------------------------------------------------

    def _back_up(self) -> None:
        from datetime import date

        from PySide6.QtWidgets import QFileDialog

        from sprigcast.app.file_pick import quiet_file_pickers

        quiet_file_pickers()
        name = f"SprigCast Quotes {date.today().isoformat()}.db"
        path, _kind = QFileDialog.getSaveFileName(self, tt("Back Up Quotes"), name, tr("Quote book (*.db)"))
        if path:
            self.back_up_to(path)

    def back_up_to(self, path: str) -> None:
        def back(count: int | None, error: Exception | None) -> None:
            if error is not None:
                self.say(tr("Couldn't save the copy: {why}", why=getattr(error, "strerror", None) or str(error)),
                         True)
                return
            self.say(tr("Backed up {count} quotes.", count=f"{count:,}"))

        self.run(lambda: _book().backup(path), back)
