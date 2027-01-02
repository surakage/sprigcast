"""Stream details: your title, category, tags, description, privacy and thumbnail, saved straight to the platform.

    Stream details
    [ Twitch ] [ YouTube ] [ Kick ]
    Signed in as slothbloom                    Sign out
    Title        [ Chill games and sloth facts          ]
    Category     [ Just Chatting                        ]
    Tags         [ Cozy, English                        ]
    Saved to Twitch.                     [ Close ] [ Save ]

The card shows at once and fills itself: reading from the platform, looking up a category and saving all run
on a worker that gets plain values and never the card (output/stream_details.py). Nothing runs while it's
closed, and nothing here is in the way of going live: a failed save is a quiet line on the card.
"""

from __future__ import annotations

import html
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QSize, QStringListModel, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, platform_logos, theme  # noqa: F401 (icons: the category's search mark)
from sprigcast.app.card import FIELD_STYLE, PRIMARY_PILL, CardDialog
from sprigcast.app.tag_field import TagBox
from sprigcast.output import stream_details as sd
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

TAB_STYLE = (  # a place's tab: its logo on the dark strip; the shown one sits on the selected colour
    "QPushButton { background: transparent; border: none; border-radius: 10px; padding: 7px 8px; font-weight: 700;"
    f" color: {theme.MUTED}; }}"
    f"QPushButton:hover {{ background: {theme.RAISED}; }}"
    + theme.pick_checked("QPushButton")  # the brand's silver pick (user 2026-12-10)
    + f"QPushButton:focus {{ border: 1px solid {theme.ACCENT}; }}")
LABEL_W = 92
THUMB_W, THUMB_H = 64, 36  # the thumbnail's small picture (V1)
WIDE_THUMB = (144, 81)  # side by side, the Video card has the room to show it properly
THUMB_EMPTY = (f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {theme.SELECT_BG}, stop:1 {theme.CHROME});"
               f" border: 1px solid {theme.CARD_EDGE}; border-radius: 7px;")
CHANGE_TEXT = "Nothing is scheduled on YouTube. A change saved here sets up your next stream."
WAITING_TEXT = "Nothing is scheduled on YouTube. Save sets up your next stream."
PRIVACY_TEXT = "On YouTube this stream is {there} right now. Save makes it {mine}."
LAST_TEXT = "Nothing is scheduled on YouTube, so this is your last stream's. Save sets up your next one."
DUAL_SETUP_URL = "https://www.youtube.com/live_dashboard"  # opens YouTube Studio's Live Control Room  # every platform chip the same width
SEARCH_WAIT_MS = 350  # look a category up once typing pauses
PRIVACY_NAMES = {"public": "Public", "unlisted": "Unlisted", "private": "Private"}
# Dew, build 18: a test left Privacy on Private, and nothing said the next real stream would go out private too
PRIVACY_WARN = {"private": "Only you can watch", "unlisted": "Only people with the link can watch"}
LATENCY_NAMES = {"normal": "Normal", "low": "Low", "ultraLow": "Ultra Low"}
LATENCY_TIP = ("How far behind live your viewers are. Low and Ultra Low keep chat closer to the stream; Ultra Low "
               "turns off captions and anything above 1080p on YouTube. Set before the stream starts.")
BOX_STYLE = (f"QPlainTextEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
             f" padding: 6px 8px; color: {theme.TEXT}; font-weight: 600; }} QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}")


class Jobs:
    """Runs a function on a worker and hands its answer back on the UI thread.

    The worker gets only the function and its plain arguments; the answer waits in a dict until a short UI timer
    picks it up. The timer runs only while something is out, and after stop() no answer is handed back."""

    def __init__(self, owner: QWidget):
        self._out: list[tuple[threading.Thread, dict, Callable]] = []
        self._stopped = False
        self._timer = QTimer(owner)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._check)

    def run(self, fn: Callable, *args, done: Callable[[object, Exception | None], None]) -> None:
        box: dict = {}

        def work() -> None:  # on the worker: no Qt widgets in here
            try:
                box["value"] = fn(*args)
            except Exception as exc:  # noqa: BLE001 (handed back, worded for the person)
                if not isinstance(exc, sd.DetailsError):
                    log.warning("stream details: %s failed", getattr(fn, "__name__", "job"), exc_info=True)
                box["error"] = exc

        thread = threading.Thread(target=work, name="stream-details", daemon=True)
        self._out.append((thread, box, done))
        thread.start()
        self._timer.start()

    def busy(self) -> bool:
        return any(thread.is_alive() for thread, _, _ in self._out)

    def _check(self) -> None:
        finished = [job for job in self._out if not job[0].is_alive()]
        self._out = [job for job in self._out if job[0].is_alive()]
        if not self._out:
            self._timer.stop()
        for _, box, done in finished:
            if not self._stopped:
                done(box.get("value"), box.get("error"))

    def stop(self) -> None:
        self._stopped = True
        self._timer.stop()


def _combo_style() -> str:
    from sprigcast.app.starter import combo_style

    return combo_style()


def _row(label: str, field: QWidget, hug: bool = False) -> QHBoxLayout:
    """hug: the field keeps its own width instead of filling the row."""
    row = QHBoxLayout()
    row.setSpacing(10)
    name = QLabel(tr(label))
    name.setFixedWidth(LABEL_W)
    name.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-weight: 700;")
    if isinstance(field, TagBox):  # level with its field, not the middle of the chips and rules under it
        name.setMinimumHeight(36)
    row.addWidget(name, 0, Qt.AlignmentFlag.AlignTop if isinstance(field, (QPlainTextEdit, TagBox))
                  else Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(field, 0 if hug else 1)
    if hug:
        row.addStretch(1)
    return row


def _link(text: str) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.LINK_STYLE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _quiet(text: str = "") -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
    return label


def best_first(names: list[str], text: str) -> list[str]:
    """The exact name first, then names that start with what was typed, then the rest as found."""
    low = text.strip().lower()
    return sorted(names, key=lambda n: (n.lower() != low, not n.lower().startswith(low)))


class Pane(QWidget):
    """One platform's fields, with its sign-in state."""

    def __init__(self, service: str, dialog: StreamDetailsDialog, key_ref: str | None = None,
                 vertical_key_ref: str | None = None, parent: QWidget | None = None, wide: bool = False):
        """wide: in a place's own pop-up (place_dialog.py): its cards side by side, the account in the heading, and
        Save sends only what was changed."""
        # Made inside the card it ends up in: put in afterwards, Qt went through every field again to hand it the
        # card's look (part of the 61 ms the card took to open on the PC while live, 2026-11-19).
        super().__init__(parent or getattr(dialog, "_card", None))
        self.wide = wide
        self.read: sd.Details | str = ""  # the fields as filled in, to tell a change
        self.reading = False
        self.shown_account = ""
        self.service, self.dialog = service, dialog
        self.vertical_key_ref = vertical_key_ref  # YouTube Dual stream: the vertical destination's key
        self.key_ref = key_ref  # YouTube: this destination's stream key, so it edits the stream that key goes to
        self.details = sd.Details()
        self.loaded = False
        self.found: dict[str, str] = {}  # category name -> id, from the last look-up
        self.thumb_path = ""
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)

        # Signed in as ... (signing in and out is on the place, in Settings → Stream)
        who = QHBoxLayout()
        self.who = _quiet()
        self.who.setTextFormat(Qt.TextFormat.RichText)  # the green dot, then the account (V1)
        self.who.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-weight: 600;")
        who.addWidget(self.who, 1)
        if wide:
            self.who.setParent(None)
            who.deleteLater()
        else:
            box.addLayout(who)

        # Not signed in: a line and a button that opens Settings → Stream on this place
        from sprigcast.app.card import section

        self.signed_out, signed_box = section("", spacing=8)
        out = QHBoxLayout()
        signed_box.addLayout(out)
        self.why = _quiet()
        out.addWidget(self.why, 1)
        self.sign_in = QPushButton(tt("Sign in"))
        self.sign_in.setStyleSheet(PRIMARY_PILL)
        self.sign_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sign_in.clicked.connect(self._sign_in)
        out.addWidget(self.sign_in, 0, Qt.AlignmentFlag.AlignTop)
        self.signed_out.setVisible(False)
        box.addWidget(self.signed_out)

        self.form = QWidget()
        outer = QVBoxLayout(self.form)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        # (user 2026-12-04 "break up the sections so that they dont look like one flat card") what viewers see in
        # its own card; YouTube's video settings in a second one
        from sprigcast.app import card as cards

        whats_on, form = cards.section("What's On", spacing=10)
        side = QHBoxLayout() if wide else outer  # the cards: side by side, or one under the other
        if wide:
            side.setSpacing(14)
            outer.addLayout(side)
        side.addWidget(whats_on, 1)
        self.title = self._edit("Title")
        self.title.setMaxLength(sd.TITLE_MAX[service])
        form.addLayout(_row(tr("Title"), tr(self.title)))
        self.category = self.tags = self.description = self.privacy = self.latency = self.language = None
        self._said_keep = False
        self._tags_edited = False  # (Kick: an untouched empty box leaves Kick's tags as they are)
        self.waiting_note = None
        if service in ("twitch", "kick"):
            self.category = self._edit("Search")
            from sprigcast.app import icons

            self.category.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
            from sprigcast.app import a11y

            a11y.name_field(self.category)  # (Dew, trial 3) its search and clear buttons named for screen readers
            self._model = QStringListModel(self)
            completer = QCompleter(self._model, self)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)  # narrows as you type
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.activated.connect(self._picked)
            self.category.setCompleter(completer)
            self.category.textEdited.connect(self._typed)
            self._search_timer = QTimer(self)
            self._search_timer.setSingleShot(True)
            self._search_timer.setInterval(SEARCH_WAIT_MS)
            self._search_timer.timeout.connect(self._search)
            form.addLayout(_row(tr("Category"), self.category))
        if service in ("twitch", "kick"):  # YouTube's go under its description; Kick's since Root's PR 3231 (24/7)
            if service == "twitch":
                self.language = QComboBox()
                for key, name in sd.TWITCH_LANGUAGES.items():
                    self.language.addItem(tr(name) if key == "other" else name, key)
                self.language.setStyleSheet(_combo_style())
                cards.snug_combo(self.language, 120)
            self.tags = TagBox(service)
            self.tags.edited.connect(self._tags_touched)
            if wide:
                if self.language is not None:
                    form.addLayout(_row(tr("Language"), self.language, hug=True))
                form.addStretch(1)
                tags, tag_box = cards.section("Tags", spacing=10)
                tag_box.addWidget(self.tags)
                tag_box.addStretch(1)
                side.addWidget(tags, 1)
            else:
                form.addLayout(_row(tr("Tags"), self.tags))
                if self.language is not None:
                    form.addLayout(_row(tr("Language"), self.language, hug=True))
        if service == "youtube":
            self.description = QPlainTextEdit()
            self.description.setStyleSheet(BOX_STYLE)
            if wide:
                self.description.setMinimumHeight(72)  # (it takes what the Video card beside it is taller by)
                self.description.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            else:
                self.description.setFixedHeight(72)  # two lines, as the mockup
            form.addLayout(_row(tr("Description"), self.description))
            self.tags = TagBox("youtube")
            form.addLayout(_row(tr("Tags"), self.tags))
            self.privacy = QComboBox()
            for key, name in PRIVACY_NAMES.items():
                self.privacy.addItem(name, key)
            self.privacy.setStyleSheet(_combo_style())
            self.latency = QComboBox()  # (user 2026-12-20 via Maple) YouTube's latency, set on the stream made
            for key in sd.LATENCY:
                self.latency.addItem(tr(LATENCY_NAMES[key]), key)
            self.latency.setToolTip(tr(LATENCY_TIP))
            self.video_category = QComboBox()
            for key, name in sorted(sd.YOUTUBE_CATEGORIES.items(), key=lambda kv: kv[1]):
                self.video_category.addItem(name, key)
            self.video_category.setStyleSheet(self.privacy.styleSheet())
            self.latency.setStyleSheet(self.privacy.styleSheet())
            video, form = cards.section("Video", spacing=10)
            side.addWidget(video, 1)
            form.addLayout(_row(tr("Category"), self.video_category))  # (V1: Category, then Privacy)
            form.addLayout(_row(tr("Privacy"), self.privacy))
            self.privacy_warn = QLabel()
            self.privacy_warn.setStyleSheet(f"color: {theme.WARN}; background: transparent;")
            self.privacy_warn.setVisible(False)
            warn_row = QHBoxLayout()
            warn_row.addSpacing(LABEL_W + 10)  # under the box, not under its name
            warn_row.addWidget(self.privacy_warn, 1)
            form.addLayout(warn_row)
            self.privacy.currentIndexChanged.connect(self._privacy_changed)
            form.addLayout(_row(tr("Latency"), self.latency))
            thumb = QWidget()
            tl = QHBoxLayout(thumb)
            tl.setContentsMargins(0, 0, 0, 0)
            tl.setSpacing(10)
            self.thumb_pic = QLabel()  # V1: the picture itself, small, beside Choose…
            self.thumb_size = WIDE_THUMB if wide else (THUMB_W, THUMB_H)
            self.thumb_pic.setFixedSize(*self.thumb_size)
            self.thumb_pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.thumb_pic.setStyleSheet(THUMB_EMPTY)
            tl.addWidget(self.thumb_pic)
            choose = QPushButton(tt("Choose…"))
            choose.setStyleSheet(theme.button_style(10, "5px 12px"))
            choose.setCursor(Qt.CursorShape.PointingHandCursor)
            choose.clicked.connect(self._choose_thumb)
            tl.addWidget(choose)
            self.thumb_name = _quiet("")  # (V1: no words until a picture is picked; then its name)
            tl.addWidget(self.thumb_name, 1)
            self.thumb_clear = _link(tr("Keep current"))
            self.thumb_clear.clicked.connect(lambda: self._set_thumb(""))
            self.thumb_clear.setVisible(False)
            tl.addWidget(self.thumb_clear)
            form.addLayout(_row(tr("Thumbnail"), thumb))
            if wide:
                form.addStretch(1)
            self.waiting_note = _quiet(WAITING_TEXT)
            self.waiting_note.setVisible(False)
            outer.addWidget(self.waiting_note)
            # Dual stream: YouTube's API can't join the vertical key to the stream, so say where it's done once.
            self.dual_note = QLabel("")
            self.dual_note.setWordWrap(True)
            self.dual_note.setOpenExternalLinks(True)
            self.dual_note.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
            self.dual_note.setVisible(False)
            outer.addWidget(self.dual_note)
        self.form.setVisible(False)
        box.addWidget(self.form)

    def _edit(self, placeholder: str) -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(tr(placeholder))
        edit.setStyleSheet(FIELD_STYLE)
        edit.setMinimumHeight(34)
        return edit

    # States ---------------------------------------------------------------------------------------------

    def load(self) -> None:
        """Read the platform's details, unless nobody is signed in (that's known without the credential store)."""
        label = sd.LABELS[self.service]
        name = self.shown_account = sd.account(self.service)
        if not name:
            self.show_signed_out(f"Sign in to {label} to change your stream details.")
            return
        self.who.setText(f'<span style="color:{theme.ACCENT}">●</span>&nbsp; {html.escape(name)}')
        self.who.setToolTip(tr("Signed in as {name}", name=name))
        self.who.setVisible(not self.wide)
        self.reading = True
        self.signed_out.setVisible(False)
        self.form.setVisible(True)
        self.form.setEnabled(False)
        self.dialog.say(f"Reading from {label}…")
        self.dialog.jobs.run(sd.load, self.service, self.key_ref, self.vertical_key_ref, done=self._loaded)

    def show_signed_out(self, why: str) -> None:
        self.loaded = False
        self.who.setText("")
        self.who.setVisible(False)
        self.form.setVisible(False)
        self.why.setText(tr(why))
        self.sign_in.setText(tt("Sign in"))
        self.signed_out.setVisible(True)
        self.dialog.say("")
        self.dialog.refresh_save()

    def _loaded(self, details, error) -> None:
        self.reading = False
        if isinstance(error, sd.NeedsSignIn):
            self.show_signed_out(str(error))
            return
        if error is not None:
            self.dialog.say(str(error) if isinstance(error, sd.DetailsError)
                            else f"Couldn't read from {sd.LABELS[self.service]}.", warn=True)
            return
        self.details = details
        self.loaded = True
        self.form.setEnabled(True)
        for field, text in ((self.title, details.title), (self.category, details.category),
                            (self.tags, ", ".join(details.tags))):
            if field is not None:
                field.setText(text)
                if isinstance(field, QLineEdit):
                    field.setCursorPosition(0)  # a long title opens at its start, not its end
        if self.category is not None and details.category:
            self.found = {details.category: details.category_id}
        if self.language is not None:
            if details.language and self.language.findData(details.language) < 0:  # one Twitch added since
                self.language.addItem(details.language, details.language)
            self.language.setCurrentIndex(self.language.findData(details.language))
        if self.description is not None:
            self.description.setPlainText(details.description)
            self.privacy.setCurrentIndex(max(0, self.privacy.findData(details.privacy)))
            self.latency.setCurrentIndex(max(0, self.latency.findData(details.latency)))
            found = self.video_category.findData(details.video_category or "20")  # a new stream: Gaming
            self.video_category.setCurrentIndex(max(0, found))
            if details.broadcast_id and details.youtube_privacy:  # YouTube has the waiting stream otherwise
                there = PRIVACY_NAMES.get(details.youtube_privacy, details.youtube_privacy.title())
                self.waiting_note.setText(PRIVACY_TEXT.format(there=there, mine=PRIVACY_NAMES[details.privacy]))
                self.waiting_note.setVisible(True)
            else:
                self.waiting_note.setText(tr(CHANGE_TEXT if self.wide else LAST_TEXT if details.from_last else WAITING_TEXT))
                self.waiting_note.setVisible(not details.broadcast_id)
            self.show_dual_note(details.vertical_key_name)
        self.read = self.gather()
        self.dialog.say("" if self.description is not None else details.note)
        self.dialog.refresh_save()

    def _privacy_changed(self, *_args) -> None:
        """Private or Unlisted says who can watch, in the warning color, so a test's setting isn't kept unseen."""
        key = self.privacy.currentData()
        words = PRIVACY_WARN.get(key, "")
        self.privacy_warn.setText(tr(words) if words else "")
        self.privacy_warn.setVisible(bool(words))
        if words and key != getattr(self, "_privacy_said", None):
            log.info("stream details: youtube privacy is %s, so the warning shows", key)
        self._privacy_said = key

    def show_dual_note(self, key_name: str) -> None:
        if not key_name:
            self.dual_note.setVisible(False)
            return
        import html

        self.dual_note.setText(
            tr("Vertical joins this stream: in <a href=\"{DUAL_SETUP_URL}\" style=\"color: {ACCENT};\">Live Control Room</a>, turn on Dual stream, set Vertical to Encoder and pick <b>{value}</b>.", DUAL_SETUP_URL=DUAL_SETUP_URL, ACCENT=theme.ACCENT, value=html.escape(key_name)))
        self.dual_note.setVisible(True)

    # Category look-up -----------------------------------------------------------------------------------

    def _typed(self, _text: str) -> None:
        self._search_timer.start()

    def _search(self) -> None:
        text = self.category.text().strip()
        if len(text) < 2:
            return
        self.dialog.jobs.run(sd.search_categories, self.service, text, done=lambda found, error, t=text:
                             self._found(t, found, error))

    def _found(self, text: str, found, error) -> None:
        if error is not None or self.category.text().strip() != text:
            return  # a failed look-up says nothing; typing on looks again
        for cid, name in found or []:
            self.found[name] = cid
        self._model.setStringList(best_first([name for _, name in found or []], text))
        if found and self.category.hasFocus():
            completer = self.category.completer()
            completer.setCompletionPrefix(self.category.text())  # the list keeps up with what's typed by now
            completer.complete()

    def _picked(self, name: str) -> None:
        self.category.setText(name)

    # Thumbnail ------------------------------------------------------------------------------------------

    def _choose_thumb(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Thumbnail"), "", tr("Pictures (*.png *.jpg *.jpeg *.bmp *.webp)"))
        if path:
            self._set_thumb(path)

    def _set_thumb(self, path: str) -> None:
        self.thumb_path = path
        self.thumb_name.setText((os.path.basename(path) if path else ""))
        self.thumb_name.setToolTip(path)
        self.thumb_clear.setVisible(bool(path))
        from PySide6.QtGui import QPixmap

        picture = QPixmap(path) if path else QPixmap()
        if picture.isNull():
            self.thumb_pic.clear()
            self.thumb_pic.setStyleSheet(THUMB_EMPTY)
        else:
            ratio = max(2.0, self.devicePixelRatioF())
            shown = picture.scaled(int(self.thumb_size[0] * ratio), int(self.thumb_size[1] * ratio), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
            shown.setDevicePixelRatio(ratio)
            self.thumb_pic.setPixmap(shown)
            self.thumb_pic.setStyleSheet(f"background: transparent; border: 1px solid {theme.CARD_EDGE}; border-radius: 7px;")

    # Sign in and out ------------------------------------------------------------------------------------

    def _sign_in(self) -> None:
        """Settings opens over the card on this platform's place; whoever is signed in afterwards is read again."""
        self.dialog.open_accounts(self.dialog, self.service)
        self.dialog.reload(self.service)  # horizontal and vertical YouTube share the sign-in

    # Save -----------------------------------------------------------------------------------------------

    def _tags_touched(self) -> None:
        self._tags_edited = True

    def changed(self) -> bool:
        """Something here differs from what the platform has."""
        return self.loaded and (bool(self.thumb_path) or self.gather() != self.read)

    def gather(self) -> sd.Details | str:
        """The details to send, or why they can't go yet."""
        details = sd.Details(**{**self.details.__dict__, "tags": list(self.details.tags), "note": ""})
        details.title = self.title.text().strip()
        if not details.title:
            return "Add a title."
        if self.category is not None:
            text = self.category.text().strip()
            if not text:
                details.category, details.category_id = "", ""
            else:
                match = next((n for n in self.found if n.lower() == text.lower()), None)
                if match is None:
                    return "Pick a category from the list."
                details.category, details.category_id = match, self.found[match]
        if self.tags is not None:
            if self.service == "twitch":
                details.tags = sd.clean_tags(self.tags.text())
                problem = sd.tag_problem(details.tags)
            elif self.service == "kick":
                details.tags = sd.split_tags(self.tags.text())
                problem = sd.kick_tag_problem(details.tags)
                # Kick read nothing back (offline): an empty box nobody touched would send [] and clear the tags
                # set on Kick's own site (Alder 01-01), so they're left as they are
                details.keep_tags = details.unread and not self._tags_edited and not details.tags
                if details.keep_tags and not self._said_keep:  # (gather runs for every change check: once)
                    self._said_keep = True
                    log.info("details: Kick's tags left as they are (none read back, the box untouched)")
            else:
                details.tags = sd.split_tags(self.tags.text())
                problem = sd.youtube_tag_problem(details.tags) if self.service == "youtube" else None
            if problem:
                return problem
        if self.language is not None:
            details.language = self.language.currentData() or ""
        if self.description is not None:
            details.description = self.description.toPlainText()
            details.privacy = self.privacy.currentData()
            details.latency = self.latency.currentData()
            details.video_category = self.video_category.currentData()
        return details

    def saved(self, details: sd.Details) -> None:
        self.details = details
        if self.tags is not None:
            self.tags.setText(", ".join(details.tags))
        if self.waiting_note is not None:
            self.waiting_note.setVisible(not details.broadcast_id)
            self._set_thumb("")
        self.details.old_language = details.language
        self.read = self.gather()


def places_for(outputs) -> list[Place]:
    """The chips for your Destinations: one per platform. Horizontal and vertical YouTube are one live stream
    (YouTube's Dual stream: one watch page, one chat, one set of details), so they share one chip, which edits
    the stream on the horizontal key and never makes a separate one for the vertical key."""
    places: list[Place] = []
    youtube = [o for o in outputs if o.service == "youtube"]
    main = next((o for o in youtube if o.canvas == "horizontal" and o.key_ref), None) or \
        next((o for o in youtube if o.key_ref), None)
    vertical = next((o for o in youtube if o.canvas == "vertical" and o.key_ref and o is not main), None)
    for output in outputs:
        if output.service in sd.SERVICES and all(p.service != output.service for p in places):
            if output.service == "youtube":
                places.append(Place("youtube", "youtube", "YouTube", main.key_ref if main else None,
                                    vertical.key_ref if vertical else None))
            else:
                places.append(Place(output.service, output.service, sd.LABELS[output.service]))
    return places


@dataclass
class Place:
    """One chip: a platform, or one YouTube destination."""

    id: str
    service: str
    label: str
    key_ref: str | None = None
    vertical_key_ref: str | None = None  # YouTube: the vertical destination that joins through Dual stream


class StreamDetailsDialog(CardDialog):
    """modal(StreamDetailsDialog(...)). places: the chips (places_for), first one shown first; plain service names
    work too. Only your platforms get a chip; with none, the card says to add one."""

    def __init__(self, parent: QWidget | None = None, places: list | None = None,
                 youtube_key_ref: str | None = None, connect_twitch: Callable[[QWidget], object] | None = None,
                 open_accounts: Callable[[QWidget, str], object] | None = None):
        long = sum(1 for p in places or [] if not isinstance(p, str) and len(p.label) > 8)  # "YouTube Vertical"
        super().__init__("Stream details", parent, width=740 if len(places or []) > 3 and long else 560)
        self.jobs = Jobs(self)
        self.connect_twitch = connect_twitch or (lambda _parent: None)  # older callers; Settings → Stream does it now
        if open_accounts is None:
            from sprigcast.app.accounts_page import open_accounts
        self.open_accounts = open_accounts
        self.places: dict[str, Place] = {}
        for place in places or []:
            if isinstance(place, str):
                place = Place(place, place, sd.LABELS.get(place, place), youtube_key_ref if place == "youtube" else None)
            if place.service in sd.SERVICES and place.id not in self.places:
                self.places[place.id] = place
        order = list(self.places)

        # (0.8 flat) head bar with its tile; the places' tab bar, then the pane's flat sections; Cancel and Save in
        # the foot bar (Cancel does what the round × did)
        self.flat_shell(("broadcast", "rose"))

        strip = QFrame()
        strip.setObjectName("detailTabs")
        strip.setStyleSheet(f"#detailTabs {{ background: {theme.CHROME}; border: 1px solid {theme.CARD_EDGE};"
                            " border-radius: 14px; }")
        chips = QHBoxLayout(strip)
        chips.setContentsMargins(4, 4, 4, 4)
        chips.setSpacing(4)
        self.chips: dict[str, QPushButton] = {}
        shared = [p.service for p in self.places.values()]
        for pid in order:
            place = self.places[pid]
            chip = QPushButton(tr(place.label) if shared.count(place.service) > 1 else "")
            chip.setIcon(QIcon(platform_logos.tile(place.service, 20)))
            chip.setIconSize(QSize(20, 20))
            chip.setToolTip(tr(place.label))
            chip.setAccessibleName(tr(place.label))
            chip.setCheckable(True)
            chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            chip.setStyleSheet(TAB_STYLE)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, p=pid: self.show_service(p))
            chips.addWidget(chip)
            self.chips[pid] = chip
        if len(self.chips) > 1:  # (Petal row 39) one place alone: no bar with only its logo in it
            self.body.addWidget(strip)
        else:
            strip.hide()

        self.panes: dict[str, Pane] = {}
        self.pane_box = QVBoxLayout()
        self.body.addLayout(self.pane_box)

        self.save_button = self.add_buttons("Save", "Close")  # Save keeps it open, so the other button is Close
        self.save_button.clicked.disconnect()
        self.save_button.clicked.connect(self._save)
        self.save_button.setDefault(False)
        self.note = _quiet()
        self.button_row.insertWidget(0, self.note, 1)
        self.current = ""
        self._saving = False
        if order:
            self.show_service(order[0])
        else:
            self.pane_box.addWidget(_quiet("Add Twitch, YouTube or Kick under Destinations first."))
            self.refresh_save()

    def show_service(self, pid: str) -> None:
        """Show one chip's pane; it reads its details the first time it's shown."""
        for key, chip in self.chips.items():
            chip.setChecked(key == pid)
        for pane in self.panes.values():
            pane.setVisible(False)
        self.current = pid
        pane = self.panes.get(pid)
        self.say("")
        if pane is None:
            place = self.places[pid]
            pane = self.panes[pid] = Pane(place.service, self, place.key_ref, place.vertical_key_ref)
            self.pane_box.addWidget(pane)
            pane.load()
            from sprigcast.app.card import flatten_all

            flatten_all(pane)  # (0.8 flat) its cards as tinted bars
        pane.setVisible(True)
        self.refresh_save()

    def reload(self, service: str) -> None:
        """After signing in: every pane of that platform reads again."""
        for pane in self.panes.values():
            if pane.service == service:
                pane.load()

    def say(self, text: str, warn: bool = False, good: bool = False) -> None:
        colour = theme.WARN if warn else theme.ACCENT if good else theme.MUTED
        self.note.setStyleSheet(f"color: {colour}; background: transparent;")
        self.note.setText(tr(text))

    def refresh_save(self) -> None:
        pane = self.panes.get(self.current)
        self.save_button.setEnabled(bool(pane and pane.loaded) and not self._saving)

    def _save(self) -> None:
        pane = self.panes.get(self.current)
        if pane is None or not pane.loaded or self._saving:
            return
        details = pane.gather()
        if isinstance(details, str):
            self.say(details, warn=True)
            return
        service = pane.service
        self._saving = True
        self.refresh_save()
        self.say(f"Saving to {sd.LABELS[service]}…")
        self.jobs.run(sd.save, service, details, pane.thumb_path, pane.key_ref,
                      done=lambda saved, error, p=pane: self._saved(p, saved, error))

    def _saved(self, pane: Pane, saved, error) -> None:
        self._saving = False
        label = sd.LABELS[pane.service]
        if error is None:
            pane.saved(saved)
            if self.panes.get(self.current) is pane:
                if saved.note:
                    self.say(saved.note, warn=True)
                else:
                    self.say(f"Saved to {label}.", good=True)
        elif isinstance(error, sd.NeedsSignIn):
            pane.show_signed_out(str(error))
        else:
            self.say(str(error) if isinstance(error, sd.DetailsError) else f"Couldn't save to {label}.", warn=True)
        self.refresh_save()

    def done(self, result: int) -> None:  # noqa: D401 (Qt override)
        """Closing stops handing answers back; a worker still on a web call ends by itself and touches nothing."""
        self.jobs.stop()
        super().done(result)
