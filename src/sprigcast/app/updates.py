"""Check for updates: the window side of sprigcast/update.py.

- Two checks only (user 2026-12-02): one when SprigCast opens (a few seconds in, if Settings → Updates
  allows it), and one whenever you ask. Nothing is looked for on a timer while SprigCast stays open: an update
  that comes out meanwhile is found when you ask, or the next time SprigCast opens.
- A test build also hears about newer test builds ("Beta 0.5 test build 3 is ready"), so testers update in place.
  The channel (stable, test builds, or both) is kept in updates/channel; the choice shows in Settings from
  Version 1 on, until then a test build uses both and a release copy stable.
- Tools → Check for updates… and the Check now button in Settings ask right away.
- A rounded pop-up shows the new version and what's new, with Update now, Later or Skip this version. Update now
  downloads and checks the installer, closes SprigCast and lets Setup put the new version in and start it again.
- Nothing is updated while live or recording (user 2026-12-28: "do not ever let it update when the streamer is
  live"): Update now is off until you stop, and going live stops a download that's under way.
- Never pops up by itself except right after opening (user 2026-12-28: "it should only pop up automatically when
  the app first open after that it will need to be manually updated"). Found while live or recording, it isn't
  shown later either: Settings > App says it's there, and Check now shows it.
"""

from __future__ import annotations

import re

import logging
import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from sprigcast import __version__, short_version, test_build, update
from sprigcast.app.modal import modal
from sprigcast.app import pop_look, theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)
PROGRESS_EVERY_S = 0.25  # download progress shown at most this often

AUTO_CHECK = "updates/auto_check"
SKIPPED = "updates/skipped"
LAST_CHECK = "updates/last_check"
CHANNEL = "updates/channel"
# After start, once the window is up. The look itself is on a helper thread. It was 20 s, long enough to open Settings
# and press Check now first (user's PC, 2026-12-28: opened 23:20:01, Settings at 23:20:16).
FIRST_CHECK_MS = 4_000
# The opening check's pop-up waits until start-up has settled: a 4-core AMD laptop still loading spent 2.3 s making it
# (Mike, build 11). Settled = SETTLE_BEATS looks in a row that came on time, or SETTLE_MOST_S after opening.
SETTLE_BEAT_MS, SETTLE_LATE_S, SETTLE_BEATS, SETTLE_MOST_S = 250, 0.1, 8, 45.0
HELD_RETRY_MS = 1_000  # and while another pop-up or menu is open
AIR_WATCH_MS = 1_000  # how often an open pop-up looks whether you went live or stopped


_found: str | None = None  # what this run's last good check found: "" up to date, a version's name, None not checked


def found_this_run() -> str | None:
    """"" when a check this run found nothing newer, the newer version's name, or None when none has answered."""
    return _found


def auto_check_enabled() -> bool:
    return QSettings().value(AUTO_CHECK, True, type=bool)


def channel() -> str:
    """The saved update channel when it's one we know, else the build's own default."""
    if update.private_copy():  # a private build is never offered a numbered test build: it may be older
        return update.STABLE
    saved = QSettings().value(CHANNEL, "", type=str)
    return saved if saved in update.CHANNELS else update.default_channel()


CHANNEL_NAMES = (("Stable versions", update.STABLE), ("Test builds", update.TESTS),
                 ("Stable versions and test builds", update.BOTH))


def channel_choice_shown() -> bool:
    """Settings → Updates offers Stable or Test builds (A5, user 2026-12-09), except on a private build, which is
    never offered anything it can't place (update.private_copy)."""
    return not update.private_copy()


def this_build() -> str:
    """"Beta 0.5 test build 2" or "Beta 0.5"."""
    return short_version(__version__, test_build())


def downloads_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base or Path.home()) / "Updates"


def _mb(n: int) -> str:
    return f"{n / 1_000_000:.0f} MB"


NOTES_CSS = (  # the changelog's headings in the app's mint, lists with room to breathe
    f"h1, h2 {{ color: {theme.TEXT_BRIGHT}; font-size: 18px; font-weight: 700; margin: 10px 0 6px 0; }}"
    f"h3, h4 {{ color: {theme.ACCENT}; font-size: 15px; font-weight: 700; margin: 12px 0 4px 0; }}"
    f"p, li {{ color: {theme.TEXT_BRIGHT}; font-size: 14px; margin: 2px 0; }}"
    f"a {{ color: {theme.ACCENT}; }}"
)


_INSTALL_PART = re.compile(r"^##[^\n]*\b(download and install|install)\b[^\n]*\n.*?(?=^## |\Z)", re.I | re.M | re.S)


# Words that tie a notes line to one system (Lichen, build 22 on Ubuntu: "To uninstall, use Windows Settings → Apps"
# still showed). A list item naming another system's own places, and not this one's, is left out.
_SYSTEM_WORDS = {
    "windows": re.compile(r"\bWindows (Settings|Credential|protected|10|11|asks)\b|\.exe\b|\*\*Windows:\*\*"),
    "mac": re.compile(r"\bmacOS\b|\bMac (Keychain|\(Apple chip\)|\(Intel\))|\.dmg\b|\*\*Mac[^*]*:\*\*|\bFinder\b"),
    "linux": re.compile(r"\.tar\.gz\b|\*\*Linux:\*\*|\bLinux key store\b"),
}
# (Lichen, v0.6.1 on Ubuntu) a line or item that opens with the system's name and a colon, bold or not: "- Mac: ...",
# "**Windows:** ...", "Mac cameras and mics: ...", "Linux: ..."
_SYSTEM_LEADS = {
    name: re.compile(rf"^\s*(?:(?:[-*+]|\d+\.)\s+)?(?:\*\*)?(?:{words})\b[^:*\n]{{0,30}}:")
    for name, words in (("windows", "Windows"), ("mac", "Mac|macOS"), ("linux", "Linux"))
}
_LEAD_NAMES = {"windows": re.compile(r"\bWindows\b"), "mac": re.compile(r"\b(Mac|macOS)\b"),
               "linux": re.compile(r"\bLinux\b")}


def _for_another(text: str, system: str) -> bool:
    """Opens with another system's name and a colon, and that lead doesn't name this one too ("Mac and Linux:")."""
    for name, lead in _SYSTEM_LEADS.items():
        found = lead.match(text) if name != system else None
        if found and not _LEAD_NAMES[system].search(found.group(0)):
            return True
    return False


_ITEM = re.compile(r"^(?P<lead>\s*)(?:[-*+]|\d+\.)\s")


def _this_system() -> str:
    import sys

    return "windows" if sys.platform.startswith("win") else "mac" if sys.platform == "darwin" else "linux"


def for_this_system(markdown: str, system: str | None = None) -> str:
    """The notes without list items that are only about another system (with their wrapped lines)."""
    system = system or _this_system()
    others = [w for name, w in _SYSTEM_WORDS.items() if name != system]
    mine = _SYSTEM_WORDS[system]
    lines, out, i = markdown.split("\n"), [], 0
    while i < len(lines):
        found = _ITEM.match(lines[i])
        if not found:
            if not _for_another(lines[i], system):  # a plain "Mac: ..." line off a Mac
                out.append(lines[i])
            i += 1
            continue
        lead, j = len(found.group("lead")), i + 1
        while j < len(lines) and lines[j].strip() and not _ITEM.match(lines[j]) \
                and len(lines[j]) - len(lines[j].lstrip()) > lead:
            j += 1  # the item's wrapped lines
        item = " ".join(line.strip() for line in lines[i:j])
        if _for_another(item, system):
            pass  # opens with another system's name: about that one only
        elif not (any(w.search(item) for w in others) and not mine.search(item)):
            out.extend(lines[i:j])
        i = j
    return "\n".join(out)


def without_install_steps(markdown: str, system: str | None = None) -> str:
    """The notes without their "Download and install" part: the update installs itself, and those steps are the
    Windows installer's (Lichen, Linux build 21: Windows' steps shown in the Update window on Ubuntu); and without
    lines only about another system (for_this_system)."""
    return for_this_system(_INSTALL_PART.sub("", markdown), system)


def notes_html(markdown: str) -> str:
    """The release notes (Markdown from the changelog) as HTML that NOTES_CSS can colour."""
    from PySide6.QtGui import QTextDocument

    doc = QTextDocument()
    doc.setMarkdown(without_install_steps(markdown))
    return doc.toHtml()


def update_unix_hint(why_not: str) -> str:
    """What the update pop-up says when a Mac copy can't update where it is: move it to Applications."""
    from sprigcast import update_unix

    return update_unix.MOVE_TO_APPLICATIONS if update_unix.MOVE_TO_APPLICATIONS in why_not else ""


class UpdatePrompt(QWidget):
    """What the pop-up shows: the sloth, the new version, what's new (scrolls), progress and the buttons.

    Sized for what it holds: the first version sat in the pop-up's smallest size, squashed so the notes and the
    buttons overlapped and the sloth didn't show (2026-11-22)."""

    WIDTH, NOTES_HEIGHT = 600, 320

    def __init__(self, release: update.Release, busy: bool, installed: bool, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.empty import ArtPicture

        self.release = release
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 4)
        layout.setSpacing(16)

        top = QHBoxLayout()
        top.setSpacing(18)
        top.addWidget(ArtPicture("happy", 96), 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addStretch(1)
        title = self.title = QLabel(tr("SprigCast {label} is ready", label=release.label))
        title.setObjectName("updateTitle")
        title.setWordWrap(True)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 20px; font-weight: 800;")
        words.addWidget(title)
        size = f" · {_mb(release.installer_size)} download" if release.installer_size else ""
        sub = QLabel(tr("You have {value}{size}", value=this_build(), size=size))
        sub.setStyleSheet(pop_look.NOTE)
        words.addWidget(sub)
        words.addStretch(1)
        top.addLayout(words, 1)
        layout.addLayout(top)

        self.notes = QTextBrowser()
        self.notes.setObjectName("updateNotes")
        self.notes.setOpenExternalLinks(True)
        self.notes.document().setDefaultStyleSheet(NOTES_CSS)
        self.notes.document().setDocumentMargin(14)
        self.notes.document().setIndentWidth(18)  # lists sit close to their heading
        self.notes.setHtml(notes_html(release.notes or tr("This version came without a list of changes.")))
        self.notes.setStyleSheet(f"QTextBrowser {{ background: {theme.SECTION}; color: {theme.TEXT_BRIGHT};"
                                 f" border: 1px solid {theme.SECTION_EDGE}; border-radius: 16px; padding: 4px; }}")
        self.notes.setFixedHeight(self.NOTES_HEIGHT)
        layout.addWidget(self.notes)

        # Download progress gets its own row between the notes and the buttons, its room kept from the start: shown
        # later into a pop-up already sized, it was drawn over the notes' bottom edge (PC, builds 2 to 7, 2026-11-27).
        progress = QVBoxLayout()
        progress.setContentsMargins(6, 0, 6, 0)
        progress.setSpacing(8)
        self.status = QLabel()
        self.status.setObjectName("updateStatus")
        self.status.setWordWrap(True)
        # the label colour, never the faded grey; its size by font (a style sheet size isn't counted while hidden,
        # and a long message then ran into the notes)
        self.status.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600;")
        progress.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setStyleSheet(f"QProgressBar {{ background: {theme.TRACK}; border: none; border-radius: 4px; }}"
                               f"QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 4px; }}")
        progress.addWidget(self.bar)
        for part in (self.status, self.bar):
            keep = part.sizePolicy()
            keep.setRetainSizeWhenHidden(True)
            part.setSizePolicy(keep)
            part.hide()
        self.status.setText(" ")  # one line's room, before there's anything to say
        layout.addLayout(progress)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.skip_button = QPushButton(tt("Skip this version"))
        self.skip_button.setStyleSheet(pop_look.PLAIN_PILL)
        buttons.addWidget(self.skip_button)
        buttons.addStretch(1)
        self.later_button = QPushButton(tt("Later"))
        self.later_button.setStyleSheet(pop_look.CLOSE_PILL)  # (user 2026-12-03) the way out is slate
        buttons.addWidget(self.later_button)
        self.go_button = QPushButton()
        self.go_button.setObjectName("updateGo")
        self.go_button.setStyleSheet(pop_look.GO_PILL)
        self.go_button.setDefault(True)
        self.go_button.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        buttons.addWidget(self.go_button)
        for button in (self.skip_button, self.later_button, self.go_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
        self.is_working = False
        self._go_text = tr("Update now")
        self._on_air_said = False  # the line under the notes says you're live
        self.set_mode(busy, installed)
        tall = max(self.later_button.sizeHint().height(), self.go_button.sizeHint().height())
        for button in (self.later_button, self.go_button):  # side by side, one height
            button.setFixedHeight(tall)
        layout.addLayout(buttons)
        self.setMinimumWidth(self.WIDTH)
        self.setMinimumHeight(layout.totalMinimumSize().height())

    def going_back(self) -> None:
        """Go Back to Stable: the same pop-up, with nothing to skip."""
        self._go_text = tt("Go Back")
        self.skip_button.hide()

    def set_mode(self, busy: bool, installed: bool) -> None:
        """Live or recording: Update now is off, and the line under the notes says why."""
        if self.is_working:
            return
        self.go_button.setText(self._go_text if installed else tr("Open download page"))
        self.go_button.setEnabled(not (busy and installed))
        if busy and installed:
            if not self._on_air_said:
                self._on_air_said = True
                self.show_status(tr("You're live or recording. You can update once you stop."))
        elif self._on_air_said:
            self._on_air_said = False
            self.status.setText(" ")
            self.status.hide()

    def show_status(self, text: str, progress: tuple[int, int] | None = None) -> None:
        self.status.setText(tr(text))
        self.status.show()
        self._room_for_status()
        if progress is None:
            self.bar.hide()
            return
        done, total = progress
        self.bar.show()
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(1000 * done / total))
        else:
            self.bar.setRange(0, 0)  # size unknown: a moving bar

    def _room_for_status(self) -> None:
        """A message longer than its one kept line (a failed download says why): the pop-up grows to hold it,
        rather than the row squeezing into the notes."""
        layout = self.layout()
        layout.activate()
        need = layout.totalMinimumSize().height()
        self.setMinimumHeight(need)
        short = need - self.height()
        window = self.window()
        if short > 0 and window is not self:
            window.setMinimumHeight(window.minimumHeight() + short)
            window.resize(window.width(), window.height() + short)

    def working(self, on: bool) -> None:
        self.is_working = on
        for button in (self.skip_button, self.go_button):
            button.setEnabled(not on)
        # the main button says what's happening (it's greyed out meanwhile)
        self.go_button.setText(tr("Downloading…") if on else self._go_text)


def fit_to(dialog: QWidget, page: QWidget) -> None:
    """Grow the pop-up to hold its page (PopUp's own smallest size, 360x260, would squash it)."""
    layout = dialog.layout()
    if layout is not None:
        layout.activate()
    want = dialog.sizeHint().expandedTo(page.minimumSizeHint())
    extra_w = dialog.width() - page.width() if page.width() else 80
    extra_h = dialog.height() - page.height() if page.height() else 140
    width = max(want.width(), page.minimumWidth() + extra_w)
    height = max(want.height(), page.minimumHeight() + extra_h)
    dialog.resize(width, height)
    dialog.setMinimumSize(width, height)


class Updater(QObject):
    """Checks, downloads and hands over to Setup. One per main window."""

    checked = Signal(object, bool, str)  # Release or None, manual, error text ("" when it worked)
    looking = Signal()  # a check started: Settings says so at once
    answered = Signal(str)  # it ended, before any pop-up about it: error text ("" when it worked)
    progressed = Signal(int, int)
    downloaded = Signal(str, str)  # installer path, problem ("" when it's safe to run)
    stable_found = Signal(object, str)  # back to stable: the newest stable release or None, error text

    def __init__(self, window: QWidget, busy: Callable[[], bool], installed: Path | None | bool = None):
        super().__init__(window)
        self.window = window
        self.busy = busy
        self.installed = update.can_update() if installed is None else bool(installed)
        self.why_not = ""  # off Windows: why it opens the download page instead of updating in place
        if installed is None and not self.installed and not update.windows():
            from sprigcast import update_unix

            self.why_not = update_unix.why_not()
            log.info("updates: this copy can't update itself: %s", self.why_not)
        self.pending: Path | None = None  # a checked installer that runs when SprigCast closes
        self.restart = False
        self._checking = False
        self._asked = False  # Check now was pressed while the opening check ran: its answer is shown like yours
        self._cancel = threading.Event()  # this download's own: set when it's called off
        self._dialog = None
        self._prompt: UpdatePrompt | None = None
        self._by_itself = False  # the pop-up open now was shown by the opening check
        self.checked.connect(self._on_checked)
        self.progressed.connect(self._on_progress)
        self.downloaded.connect(self._on_downloaded)
        self.stable_found.connect(self._on_stable_found)
        self._pinned = False  # back to stable: install exactly that release, never a newer test build instead
        self._opened = False  # the check when SprigCast opens: made once a run
        self._settling: QTimer | None = None  # runs from start() until start-up has settled
        self._held: update.Release | None = None  # the opening check's answer, not shown yet

    def start(self) -> None:
        """The one automatic check: shortly after SprigCast opens. Installed copies only."""
        if not self.installed:
            return
        folder = downloads_dir()

        def tidy() -> None:
            # On a helper thread: these small reads and deletes held the window 1-5 s on a cold disk while it was
            # made (Mike, build 20: update.py setup_slow_steps under updates.start).
            report = update.helper_report(folder)
            if report:  # how the last update went, in this run's log (the helper can't write ours)
                log.info("update: last update's helper said:\n%s", report)
            # The installer that already ran stayed in Updates until the next download (owner, build 19 -> 20:
            # 216 MB kept): once SprigCast is open again it has done its job.
            update.clear_old(folder)
            from sprigcast import go_back

            back = go_back.report()
            if back:  # how going back to the previous version went (S3)
                log.info("update: going back's helper said:\n%s", back)

        threading.Thread(target=tidy, name="update-tidy", daemon=True).start()
        # (its owner as context: a timer outliving it raised "Signal source has been deleted", Lichen, build 14)
        QTimer.singleShot(FIRST_CHECK_MS, self, lambda: self.check(manual=False))
        self._began = self._beat_at = time.perf_counter()
        self._calm = 0
        self._settling = QTimer(self)
        self._settling.setTimerType(Qt.TimerType.PreciseTimer)
        self._settling.timeout.connect(self._settle_beat)
        self._settling.start(SETTLE_BEAT_MS)

    def _settle_beat(self) -> None:
        """One look at whether the window keeps up: a beat that comes late means start-up is still at work."""
        now = time.perf_counter()
        late, self._beat_at = now - self._beat_at - SETTLE_BEAT_MS / 1000, now
        self._calm = self._calm + 1 if late < SETTLE_LATE_S else 0
        if self._settling is not None and (self._calm >= SETTLE_BEATS or now - self._began > SETTLE_MOST_S):
            self._settling.stop()
            self._settling.deleteLater()
            self._settling = None
            self._show_held()

    def _show_held(self) -> None:
        """The opening check's pop-up, once start-up has settled and nothing else is open."""
        release = self._held
        if release is None or self._settling is not None:
            return
        if self.busy():
            self._held = None
            log.info("update check: live or recording, so no pop-up; Settings shows it and Check now offers it")
        elif self._dialog is not None or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            QTimer.singleShot(HELD_RETRY_MS, self, self._show_held)
        else:
            self._held = None
            self.show_prompt(release, by_itself=True)

    # Checking --------------------------------------------------------------------

    def check(self, manual: bool = True) -> None:
        """manual=False is the check when SprigCast opens: made once a run, and only if Settings allows it. There is
        no other automatic check (user 2026-12-02: "when first open it runs a check, and if you manually request it")."""
        if self._dialog is not None:
            if manual:
                self._dialog.raise_()
            return
        if self._checking:
            # A press while a check ran did nothing at all, so Check now took a few taps (user 2026-12-28).
            self._asked = self._asked or manual
            return
        if update.private_copy():
            # A private build (the Version 1 look, from its own branch) is never offered an update: a numbered test
            # build or a release would swap it for the old look. The user pressed Update on build 38 from the V1
            # build and was put back on the old look (2026-12-03, Dew's V1 check row 1). It's replaced by hand.
            log.info("update check: not made (a private build: it's never offered updates)")
            if manual:
                self._message("Private build", f"SprigCast {this_build()} is a private build, so it isn't offered "
                              "updates. Install the next build by hand.")
            return
        settings = QSettings()
        if not manual:
            if self._opened:
                log.info("update check: not made (the check for this run was already made)")
                return
            if not auto_check_enabled() or self.pending is not None:
                log.info("update check: not made (%s)", "automatic checks are off" if self.pending is None else
                         "an update is already downloaded")
                return
            self._opened = True
        self._checking = True
        self.looking.emit()
        settings.setValue(LAST_CHECK, time.time())
        if manual and hasattr(self.window, "statusBar"):
            self.window.statusBar().showMessage(tr("Checking for updates…"), 4000)
        threading.Thread(target=self._check_worker, args=(manual,), name="update-check", daemon=True).start()

    def _check_worker(self, manual: bool) -> None:
        try:
            release = update.fetch_newest(channel())  # QSettings is safe to read here (its own instance)
        except Exception as exc:  # noqa: BLE001 (offline, GitHub down, odd reply: never crash over it)
            log.info("update check failed: %s", exc)
            self.checked.emit(None, manual, update.trouble(exc))
            return
        self.checked.emit(release, manual, "")

    def _on_checked(self, release: update.Release | None, manual: bool, error: str) -> None:
        global _found
        manual = manual or self._asked
        self._checking = self._asked = False
        if not error:
            _found = release.label if update.newer_than_this(release) else ""
        self.answered.emit(error)
        if error:
            if manual:
                self._message("Couldn't check for updates", error)
            return
        if not update.newer_than_this(release):
            log.info("update check: %s is the newest (channel %s)", this_build(), channel())
            if manual:
                self._message("You're up to date", f"SprigCast {this_build()} is the newest version.")
            return
        log.info("update check: %s is out (you have %s)", release.label, this_build())
        if not manual and QSettings().value(SKIPPED, "", type=str) == release.skip_id:
            log.info("update check: %s was skipped here before, so it isn't offered again", release.label)
            return
        if not manual and self.busy():
            # never on air, and not later either: only right after opening (user 2026-12-28, on the 24/7 Mac)
            log.info("update check: live or recording, so no pop-up; Settings shows it and Check now offers it")
            return
        if manual:
            self.show_prompt(release)
            return
        self._held = release
        self._show_held()

    # Back to stable (user 2026-12-10) ----------------------------------------------------------------------

    def back_to_stable(self) -> None:
        """A test build's Settings > Updates > Go Back to Stable: the newest stable version, offered in the update
        pop-up and installed over this test build (older is fine: Setup replaces what's there). Updates then follow
        Stable, so the next check doesn't put the test build back."""
        if self._checking or self._dialog is not None:
            return
        self._checking = True
        if hasattr(self.window, "statusBar"):
            self.window.statusBar().showMessage(tr("Looking for the newest stable version…"), 4000)

        def look() -> None:
            try:
                self.stable_found.emit(update.fetch_newest(update.STABLE), "")
            except Exception as exc:  # noqa: BLE001
                log.info("back to stable: the check failed: %s", exc)
                self.stable_found.emit(None, update.trouble(exc))

        threading.Thread(target=look, name="update-stable", daemon=True).start()

    def _on_stable_found(self, release: update.Release | None, error: str) -> None:
        self._checking = self._asked = False
        self.answered.emit("")
        if error or release is None:
            self._message("Couldn't go back to stable", error or "No stable version was found.")
            return
        log.info("back to stable: offering %s (you have %s)", release.label, this_build())
        self.show_prompt(release, back=True)

    def offer(self, release: update.Release) -> None:
        """A newer release found for a connected app (app.checkUpdates): its pop-up, as a check by hand shows it,
        except while live or recording, when it waits until both are off."""
        log.info("update check: %s is out (you have %s)", release.label, this_build())
        if self._dialog is not None:
            self._dialog.raise_()
            return
        if self.busy():  # the app shows the answer; no pop-up on air, and none later
            log.info("update check: live or recording, so no pop-up here; the app was told")
            return
        self.show_prompt(release)

    # The pop-up ------------------------------------------------------------------

    def _popup(self, title: str):
        from sprigcast.app.transitions_panel import PopUp

        dialog = PopUp(tr(title), self.window)
        dialog.done_button.hide()
        return dialog

    def _message(self, title: str, text: str) -> None:
        from sprigcast.app.card import section
        from sprigcast.app.empty import ArtPicture

        dialog = self._popup("Updates")
        page, inside = section(tt(title))  # its own card, the brand look (user 2026-11-27: on brand, less gap)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(ArtPicture("happy" if "up to date" in title else "trouble", 72),
                      0, Qt.AlignmentFlag.AlignTop)
        line = QLabel(tr(text))
        line.setObjectName("updateMessage")
        line.setWordWrap(True)
        line.setStyleSheet(pop_look.BODY)
        row.addWidget(line, 1, Qt.AlignmentFlag.AlignVCenter)
        inside.addLayout(row)
        page.setMinimumWidth(400)
        dialog.add_tab("updates", tr("Updates"), page)
        dialog.done_button.show()
        dialog.done_button.setText(tr("OK"))
        self._dialog = dialog
        try:
            modal(dialog)
        finally:
            self._dialog = None

    def on_air(self) -> None:
        """A stream or recording started. The pop-up the opening check showed by itself closes (the 24/7 Mac went
        live 58 s after it opened, and it stayed up on air: user 2026-12-28); Settings and Check now still have it.
        One you asked for stays, with Update now off. A download under way stops: it would take the stream's
        bandwidth, and nothing updates while you're live (user 2026-12-28)."""
        self._call_off("you went live or started recording")
        self._held = None  # (never on air, and not later either)
        if self._dialog is not None and self._by_itself:
            log.info("update pop-up: closed because you went live or started recording")
            self._dialog.reject()

    def _watch_air(self) -> None:
        if self._prompt is None:
            return
        if self._prompt.is_working and self.busy():  # a way of going live that didn't say so (on_air)
            self._call_off("you're live or recording")
        else:
            self._prompt.set_mode(self.busy(), self.installed)

    def _call_off(self, why: str) -> None:
        """Stop an update that's downloading, or downloaded and not yet installed."""
        if self._downloading() or self.pending is not None:
            log.info("update: stopped, %s", why)
        self._cancel.set()
        self.pending, self.restart = None, False
        if self._prompt is not None:
            if self._prompt.is_working:
                self._prompt.working(False)
                self._prompt.bar.hide()
            self._prompt.set_mode(self.busy(), self.installed)

    def show_prompt(self, release: update.Release, back: bool = False, by_itself: bool = False) -> None:
        """back: Go Back to Stable, the same pop-up for an older stable version (no Skip, "Go Back" on the button).
        by_itself: shown by the opening check, not asked for (on_air closes it)."""
        log.info("update pop-up: shown (%s, %s)", release.label, "by itself on opening" if by_itself else "asked for")
        self._held = None  # shown now (you asked): not a second time once start-up has settled
        dialog = self._popup("Update")
        prompt = UpdatePrompt(release, self.busy(), self.installed)
        if back:
            prompt.title.setText(tr("Go back to SprigCast {label}", label=release.label))
            prompt.going_back()
            prompt.set_mode(self.busy(), self.installed)
        if not self.installed and update_unix_hint(self.why_not):
            prompt.show_status(update_unix_hint(self.why_not))
        dialog.add_tab("update", tr("Update"), prompt)
        fit_to(dialog, prompt)
        prompt.later_button.clicked.connect(dialog.reject)
        prompt.skip_button.clicked.connect(lambda: (QSettings().setValue(SKIPPED, release.skip_id), dialog.reject()))
        prompt.go_button.clicked.connect(lambda: self._go(release, pinned=back))
        dialog.finished.connect(lambda _code: self._cancel.set() if prompt.is_working and self.pending is None else None)
        dialog.finished.connect(lambda code: log.info("update pop-up: closed (%s)", "accepted" if code else "not now"))
        self._dialog, self._prompt, self._by_itself = dialog, prompt, by_itself
        watch = QTimer(prompt)  # going live or stopping while it's open turns Update now off or on
        watch.timeout.connect(self._watch_air)
        watch.start(AIR_WATCH_MS)
        from sprigcast.core import pacing

        try:
            with pacing.waiting_on_user():  # its wait for an answer isn't a window that stopped answering
                modal(dialog)
        finally:
            self._dialog = self._prompt = None

    def _downloading(self) -> bool:
        return getattr(self, "_download_thread", None) is not None and self._download_thread.is_alive()

    def _go(self, release: update.Release, pinned: bool = False) -> None:
        if self.installed and self.busy():  # went live since the button was last looked at
            log.info("update: not started, you're live or recording")
            if self._prompt is not None:
                self._prompt.set_mode(True, True)
            return
        self._pinned = pinned
        if pinned:  # updates follow Stable from now on: a test build isn't offered back at the next start
            QSettings().setValue(CHANNEL, update.STABLE)
        if not self.installed:
            QDesktopServices.openUrl(QUrl(release.page_url))
            if self._dialog is not None:
                self._dialog.accept()
            return
        self.restart = True
        self._cancel = threading.Event()
        if self._prompt is not None:
            self._prompt.working(True)
            self._prompt.show_status(tr("Downloading…"), (0, release.installer_size))
        self._download_thread = threading.Thread(target=self._download_worker, args=(release,),
                                                 name="update-download", daemon=True)
        self._download_thread.start()

    def _download_worker(self, release: update.Release) -> None:
        folder, cancel = downloads_dir(), self._cancel
        # The offer may be hours old (the pop-up waits for you): get whatever is newest now, so one update lands on
        # the newest build. (PC 2026-12-02: build 33 was offered at 04:00 and taken at 17:35, after 34 came out; it
        # installed 33, started, and at once offered 34.) No answer: the one that was offered.
        try:
            newest = None if self._pinned else update.fetch_newest(channel())
            if newest is not None and newest.key > release.key:
                log.info("update: %s came out since %s was offered; getting it instead", newest.label, release.label)
                release = newest
        except Exception as exc:  # noqa: BLE001
            log.info("update: couldn't look for a newer one before downloading (%s); getting %s", exc, release.label)
        target = folder / release.installer_name
        try:
            update.clear_old(folder)
            expected = update.fetch_hash(release)
            actual = update.download(release.installer_url, target,
                                     progress=lambda done, total: self.progressed.emit(done, total or
                                                                                         release.installer_size),
                                     cancelled=cancel.is_set)
            problem = update.verify(target, actual, expected) or ""
            if not problem and not update.windows():  # the Mac's or Linux's app: unpacked and checked now
                from sprigcast import update_unix

                staged = update_unix.unpack(target, folder)
                problem = update_unix.signature_problem(staged) or ""
                target.unlink(missing_ok=True)
                target = staged
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("update download failed: %s", exc)
            problem = update.trouble(exc, fallback="The download didn't finish.")
        if problem:
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink(missing_ok=True)
        if not cancel.is_set():  # called off while it was being checked: nothing to install or say
            self.downloaded.emit(str(target), problem)

    def _on_progress(self, done: int, total: int) -> None:
        # At most PROGRESS_EVERY_S apart: each one laid the pop-up out again, and a stream of them held the
        # window 1,545 ms on a laptop (CRGPlays, 2026-11-27).
        now = time.monotonic()
        if (total and done < total) and now - getattr(self, "_progress_at", float("-inf")) < PROGRESS_EVERY_S:
            return
        self._progress_at = now
        if self._prompt is not None and self._prompt.is_working:
            text = f"Downloading… {_mb(done)} of {_mb(total)}" if total else f"Downloading… {_mb(done)}"
            self._prompt.show_status(tr(text), (done, total))

    def _on_downloaded(self, path: str, problem: str) -> None:
        if self._cancel.is_set():  # called off after its last bytes came in
            return
        if problem:
            log.warning("update not installed: %s", problem)
            if self._prompt is not None:
                self._prompt.working(False)
                self._prompt.show_status(tr(problem))
            return
        self.pending = Path(path)
        log.info("update: %s downloaded and checked", self.pending.name)
        if self.busy():
            self._call_off("you're live or recording")
            return
        if self._prompt is not None:
            self._prompt.show_status(tr("Restarting to update…"))
            self._prompt.go_button.setText(tr("Restarting…"))
        QTimer.singleShot(600, self._restart_now)

    def _restart_now(self) -> None:
        if self.pending is None:  # called off meanwhile
            return
        if self.busy():  # went live in the last moment: never cut a stream short
            self._call_off("you're live or recording")
            return
        if self._dialog is not None:
            self._dialog.accept()
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.setProperty("sprigcast_update", True)  # the log's closing line names the update (close_reason)
        self.window.close()  # closeEvent calls install_on_quit

    def install_on_quit(self) -> bool:
        """Called as SprigCast closes: hand a downloaded, checked installer to Setup. True if one was."""
        if self.pending is None or not self.pending.exists():
            return False
        try:
            update.launch_installer(self.pending, os.getpid(), self.restart)
        except OSError as exc:
            log.warning("could not start the update: %s", exc)
            return False
        self.pending = None
        return True
