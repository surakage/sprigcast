"""Sending a problem report: the card after a crash, and Help → Report a problem.

The tester writes what they were doing; with "Include the log and PC details" ticked the report is the
File → Export report zip (app/tester_report.py: logs, stream reports, crash.log, this PC and settings,
everything private hidden) plus their note. Unticked, it's only their note, the version, Windows' build and
what crashed. Nothing goes anywhere until they press Send report.

It goes to the report inbox on slothbloom.com (integrations/report-inbox: a Cloudflare Worker that keeps
reports 30 days and answers with a number like SC-7F3K2M). If that can't be reached, the zip is saved to the
Desktop instead so it can be sent by hand.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app.modal import modal
from sprigcast.app.open_folder import open_folder
from sprigcast.app import pop_look, theme, tester_report
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import machine_words, tr, tt

log = logging.getLogger(__name__)

REPORT_URL = "https://reports.slothbloom.com/v1/report"
TIMEOUT_S = 30
NOTE_MAX = 4000
TITLE_MAX = 120
# Send Feedback (V1): what the report is about. The inbox files anything else under "problem".
KINDS = ("bug", "idea", "question", "crash", "problem")
PICTURES_MAX = 10
PICTURE_SIDE = 1920  # a picture's longest side; bigger ones are made smaller (text stays readable)
PICTURE_PNG_MAX = 1_500_000  # a PNG bigger than this goes as a JPG instead
INBOX_MAX = 8 * 2**20  # the report inbox takes up to 8 MB (integrations/report-inbox MAX_BYTES)
ROOM_KEPT = 256 * 1024  # left free under INBOX_MAX for the summary, note and zip records
CLIP_SECONDS = 15
CLIP_KBPS = 2500


def report_url() -> str:
    return os.environ.get("SPRIGCAST_REPORT_URL", "").strip() or REPORT_URL


def crash_line(crash) -> str:
    """'Access violation in nvcuda64.dll · 21:42' for the top of the crash card."""
    when = ""
    try:
        started = datetime.strptime(crash.started, "%Y-%m-%d %H:%M:%S")
        when = f" · started {started:%H:%M}" if started.date() == datetime.now().date() else \
            f" · started {started:%d %b %H:%M}"
    except (TypeError, ValueError):
        pass
    return crash.summary() + when


def _summary(kind: str, crash, title: str = "", left_out: list[str] | None = None) -> str:
    from sprigcast.app.logbook import _version

    from sprigcast.core import helper_health

    lines = [f"SprigCast {_version()}", f"{tester_report._system_word()}: {tester_report._windows()}", f"Report: {kind}",
             helper_health.line()]
    if title:
        lines.append(f"Title: {title}")
    if left_out:
        lines.append("Left out (over the 8 MB a report can be): " + ", ".join(left_out))
    if crash is not None:
        lines.append(f"Crash: {crash.summary()}" + (f" (at {crash.where})" if crash.where else ""))
        if crash.started:
            lines.append(f"That run started {crash.started}")
    return "\n".join(lines) + "\n"


def make(target: Path, note: str, include: bool, crash=None, window=None, scrub=None, *, kind: str | None = None,
         title: str = "", images=(), clip: Path | None = None) -> Path:
    """Write the report zip: the note and what crashed, and with `include` the whole export report.

    Send Feedback adds its kind (bug, idea, question), a title, up to 10 pictures (attachments/picture N.png or .jpg,
    redrawn so nothing but the picture goes: no camera or place details) and a screen clip (attachments/clip.mp4).
    Pictures and clip go in while the report stays under the inbox's 8 MB; any that don't fit are named in
    summary.txt instead."""
    kind = kind if kind in KINDS else ("crash" if crash is not None else "problem")
    if include:
        collection = getattr(window, "collection", None)
        settings = None
        try:
            from PySide6.QtCore import QSettings

            settings = QSettings()
        except Exception:
            pass
        if scrub is None:
            scrub = tester_report.Scrubber.for_this_pc(tester_report.known_secrets(settings, collection))
        tester_report.build(target, collection=collection, settings=settings,
                            plugins_dir=getattr(window, "plugins_dir", None), scrub=scrub)
    else:
        scrub = scrub or tester_report.Scrubber.for_this_pc()
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED):
            pass
    title = " ".join(title.split())[:TITLE_MAX]
    left_out: list[str] = []
    with zipfile.ZipFile(target, "a", compression=zipfile.ZIP_DEFLATED) as z:
        _attach(z, target, list(images)[:PICTURES_MAX], clip, left_out)
        z.writestr("summary.txt", scrub(_summary(kind, crash, scrub(title), left_out)))
        if note.strip():
            z.writestr("note.txt", scrub(note.strip()[:NOTE_MAX]) + "\n")
    return target


def picture_bytes(path: Path) -> tuple[bytes, str] | None:
    """A picture made ready to send: redrawn (so a photo's camera and place details stay behind), its longest side
    at most PICTURE_SIDE, as PNG, or JPG when the PNG would be big (a photo). None if it isn't a picture."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    if image.isNull():
        log.info("report: %s isn't a picture SprigCast can read; left out", Path(path).suffix or "a file")
        return None
    if max(image.width(), image.height()) > PICTURE_SIDE:
        image = image.scaled(PICTURE_SIDE, PICTURE_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    # Redrawn onto a fresh picture: a copy keeps the file's text (a PNG's or photo's place and camera words).
    from PySide6.QtGui import QPainter

    clean = QImage(image.size(), QImage.Format.Format_ARGB32 if image.hasAlphaChannel() else QImage.Format.Format_RGB32)
    clean.fill(Qt.GlobalColor.transparent if image.hasAlphaChannel() else Qt.GlobalColor.black)
    painter = QPainter(clean)
    painter.drawImage(0, 0, image)
    painter.end()
    image = clean

    def encoded(fmt: str, quality: int = -1) -> bytes:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, fmt, quality)
        return bytes(buffer.data())

    data = encoded("PNG")
    if len(data) <= PICTURE_PNG_MAX:
        return data, "png"
    if image.hasAlphaChannel():
        image = image.convertToFormat(image.Format.Format_RGB32)
    return encoded("JPG", 85), "jpg"


def _attach(z: zipfile.ZipFile, target: Path, images: list, clip: Path | None, left_out: list[str]) -> None:
    """Pictures, then the clip, each only while the report stays under the inbox's limit."""
    used = target.stat().st_size if target.exists() else 0  # nothing written in this append yet
    room = INBOX_MAX - ROOM_KEPT - used
    for number, path in enumerate(images, 1):
        try:
            made = picture_bytes(Path(path))
        except OSError:
            made = None
        if made is None:
            continue
        data, ext = made
        if len(data) > room:
            left_out.append(f"picture {number}")
            continue
        z.writestr(f"attachments/picture {number}.{ext}", data, compress_type=zipfile.ZIP_STORED)
        room -= len(data) + 200
    if clip is not None:
        try:
            size = Path(clip).stat().st_size
        except OSError:
            return
        if size > room:
            left_out.append("the clip")
            return
        z.write(clip, "attachments/clip.mp4", compress_type=zipfile.ZIP_STORED)


def _install() -> str:
    try:
        from sprigcast.app.share_reports import install_id

        return install_id()
    except Exception:  # noqa: BLE001 - no settings (a test, the crash helper): send without it
        return ""


# My Reports (V1): this PC's private key ---------------------------------------------------------------------

MY_KEY = "reports/my_key"  # QSettings: a random key made on this PC; only its hash is kept by the inbox
THREAD_KINDS = ("bug", "idea", "question", "crash", "problem")  # reports that start a conversation
NOTE_MAX = 4000


def my_key(settings=None) -> str:
    """This PC's private My Reports key (64 random hex letters), made the first time it's needed. It is sent only
    to the report inbox, over HTTPS, and never shown: whoever has it can read this PC's conversations."""
    import secrets

    try:
        if settings is None:
            from PySide6.QtCore import QSettings

            settings = QSettings()
        value = str(settings.value(MY_KEY, "") or "")
        if len(value) != 64:
            value = secrets.token_hex(32)
            settings.setValue(MY_KEY, value)
        return value
    except Exception:  # noqa: BLE001 - no settings (the crash helper): no conversation for this one
        return ""


def _b64(text: str) -> str:
    import base64

    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def send(path: Path, kind: str, cause: str = "", url: str | None = None, opener=urllib.request.urlopen, *,
         note: str = "", title: str = "", attached: str = "", key: str | None = None) -> str:
    """Upload the zip; returns the report number. Raises OSError when it can't be sent. Feedback and crash reports
    also send this PC's key and the note (scrubbed), so the conversation shows under My Reports."""
    from sprigcast.app.logbook import _version

    data = path.read_bytes()
    scrub = tester_report.Scrubber.for_this_pc()
    headers = {
        "Content-Type": "application/zip",
        "User-Agent": f"SprigCast/{_version()}",
        "X-SprigCast-Version": _version(),
        "X-SprigCast-Kind": kind,
        "X-SprigCast-Install": _install(),
        "X-SprigCast-Cause": scrub(cause).encode("ascii", "ignore").decode()[:160],
    }
    if kind in THREAD_KINDS:
        key = my_key() if key is None else key
        if key:
            headers["X-SprigCast-Key"] = key
            if note.strip():
                headers["X-SprigCast-Note"] = _b64(scrub(note.strip())[:NOTE_MAX])
            if title.strip():
                headers["X-SprigCast-Title"] = _b64(scrub(" ".join(title.split()))[:TITLE_MAX])
            if attached:
                headers["X-SprigCast-Attached"] = attached.encode("ascii", "ignore").decode()[:80]
    request = urllib.request.Request(url or report_url(), data=data, method="POST", headers=headers)
    try:
        with opener(request, timeout=TIMEOUT_S) as response:
            answer = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raise OSError(f"the report inbox said {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise OSError(str(getattr(exc, "reason", exc))) from exc
    report_id = str(answer.get("id", ""))
    if not report_id:
        raise OSError("the report inbox gave no number")
    return report_id


def _inbox(path: str, method: str = "GET", body: dict | None = None, opener=urllib.request.urlopen, key: str | None = None):
    """Talk to the inbox's My Reports side with this PC's key. Raises OSError when it can't."""
    from sprigcast.app.logbook import _version

    key = my_key() if key is None else key
    if not key:
        raise OSError("no key on this PC")
    base = report_url().rsplit("/v1/", 1)[0]
    headers = {"X-SprigCast-Key": key, "User-Agent": f"SprigCast/{_version()}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{base}/v1/{path}", data=data, method=method, headers=headers)
    try:
        with opener(request, timeout=TIMEOUT_S) as response:
            return json.loads(response.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as exc:
        raise OSError(f"the report inbox said {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise OSError(str(getattr(exc, "reason", exc))) from exc


def _report_id(report_id: str) -> str:
    import re

    report_id = str(report_id or "").strip().upper()
    if not re.fullmatch(r"SC-[2-9A-HJ-NP-Z]{6}", report_id):
        raise OSError("not a report number")
    return report_id


def my_reports(opener=urllib.request.urlopen, key: str | None = None) -> list[dict]:
    """This PC's reports, newest first: [{id, title, kind, status, date, unread}] (status: sent, in_review, answered,
    fixed). Asked only when the Send Feedback card opens; raises OSError when the inbox can't be reached."""
    rows = _inbox("mine", opener=opener, key=key)
    return [row for row in rows or [] if isinstance(row, dict)]


def report_thread(report_id: str, opener=urllib.request.urlopen, key: str | None = None) -> dict:
    """One report's conversation: {id, title, kind, status, date, attachments, messages: [{from: "you"|"slothbloom",
    text, at}]}. Reading it marks the team's answers read."""
    return _inbox(f"mine/{_report_id(report_id)}", opener=opener, key=key) or {}


def reply(report_id: str, text: str, opener=urllib.request.urlopen, key: str | None = None) -> dict:
    """Write back on a report (scrubbed like the report itself); returns the conversation after it."""
    text = tester_report.Scrubber.for_this_pc()(str(text or "").strip())[:NOTE_MAX]
    if not text:
        raise OSError("nothing to send")
    return _inbox(f"mine/{_report_id(report_id)}", method="POST", body={"text": text}, opener=opener, key=key) or {}


# Cards ---------------------------------------------------------------------------------------------------


def _label(text: str, colour: str = theme.TEXT) -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {colour}; background: transparent;")
    return label


def _found_rows(crash) -> list[tuple[str, str]]:
    """The crash card's facts, only those that were recorded: when that run started, the likely cause, the line."""
    rows = []
    try:
        started = datetime.strptime(crash.started, "%Y-%m-%d %H:%M:%S")
        day = tr("Today") if started.date() == datetime.now().date() else f"{started:%d %b}"
        hour = started.hour % 12 or 12  # (Petal 422) the 12-hour time the rest of the app shows
        rows.append((tr("Started"), f"{day}, {hour}:{started:%M} {'AM' if started.hour < 12 else 'PM'}"))
    except (TypeError, ValueError):
        pass
    rows.append((tr("Likely Cause"), crash.summary()))
    if getattr(crash, "where", ""):
        rows.append((tr("Where"), crash.where.replace("\\", "/").rsplit("/", 1)[-1].replace('"', "").strip()))
    return rows


def _fact_row(name: str, value: str) -> QFrame:
    """A flat row: the name in the label colour, the value bright, a hairline under it."""
    frame = QFrame()
    frame.setObjectName("factRow")
    frame.setStyleSheet(f"#factRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}")
    line = QHBoxLayout(frame)
    line.setContentsMargins(20, 9, 20, 9)
    line.setSpacing(12)
    left = _label(name, theme.LABEL)
    left.setFixedWidth(110)
    line.addWidget(left)
    right = _label(value, theme.TEXT_BRIGHT)
    right.setStyleSheet(right.styleSheet() + " font-weight: 600;")
    line.addWidget(right, 1)
    return frame


def _link(text: str) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.LINK_STYLE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class ReportCard(CardDialog):
    """The crash card (with `crash`) or Help → Report a problem: a note, the tick box, Send report."""

    def __init__(self, parent: QWidget | None = None, crash=None):
        from sprigcast.app import card

        super().__init__("SprigCast closed unexpectedly" if crash is not None else "Report a problem", parent,
                         width=520)
        self.crash = crash
        # (0.8 flat, Petal set 7) the head bar with its tile, "What We Found" as flat rows, "Send a Report?" with the
        # note and the log's switch row, the foot bar. Only what is known is said: no row for what wasn't recorded.
        self.flat_shell(("bug", "red") if crash is not None else ("bug", "orange"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        if crash is not None:
            found, rows = card.flat_section("What We Found", 0, (0, 0, 0, 0))
            found.bar.setStyleSheet(found.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
            for name, value in _found_rows(crash):
                rows.addWidget(_fact_row(name, value))
            self.body.addWidget(found)
        ask, box = card.flat_section("Send a Report?" if crash is not None else "What Happened?", 10,
                                     (20, 12, 20, 12))
        if crash is not None:
            note = QLabel(tr("Helps Us Fix It"))
            note.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600; background: transparent;"
                               " border: none; padding: 0px;")
            card.flat_bar_row(ask).addWidget(note)
        else:
            ask.bar.setStyleSheet(ask.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText(tr("What were you doing? (Optional)") if crash is not None
                                     else "")
        self.note.setFixedHeight(80)
        box.addWidget(self.note)
        self.body.addWidget(ask)
        # (user 2026-12-03) a switch, as everywhere in the app, not a tick box: its row at the right, with what it
        # leaves out under its name
        line = QFrame()
        line.setObjectName("logRow")
        line.setStyleSheet(f"#logRow {{ background: transparent; border: none; border-top: 1px solid {theme.PANE_LINE}; }}")
        row = QHBoxLayout(line)
        row.setContentsMargins(20, 10, 20, 10)
        row.setSpacing(12)
        words = QVBoxLayout()
        words.setSpacing(2)
        name = QLabel(tt("Include the log and PC details"))
        name.setStyleSheet(pop_look.NAME)
        words.addWidget(name)
        words.addWidget(_label(tr("No keys, passwords or chat messages."), theme.MUTED))
        row.addLayout(words, 1)
        self.see = QPushButton(tt("See what's sent"))
        self.see.setStyleSheet(pop_look.PLAIN_PILL + card.BAR_BUTTON)
        self.see.setFixedHeight(28)
        self.see.setCursor(Qt.CursorShape.PointingHandCursor)
        self.see.clicked.connect(self._show_contents)
        row.addWidget(self.see)
        from sprigcast.app.live_stage import Switch

        self.include = Switch()
        self.include.setChecked(True)
        self.include.setCursor(Qt.CursorShape.PointingHandCursor)
        self.include.setAccessibleName(tt("Include the log and PC details"))
        row.addWidget(self.include)
        self.body.addWidget(line)
        self.send_button = self.add_buttons(tr("Send Report"), (tr("Not Now") if crash is not None else tr("Cancel")))
        self.foot_edge(20)
        self.note.setFocus()

    def kind(self) -> str:
        return "crash" if self.crash is not None else "problem"

    def build(self, target: Path) -> Path:
        """The report as it would be sent, made on a worker while the window keeps answering."""
        from sprigcast.core import workers

        return workers.wait_answering(make, target, self.note.toPlainText(), self.include.isChecked(),
                                      self.crash, self.parent())

    def _show_contents(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="sprigcast-report-"))
        try:
            path = self.build(folder / tester_report.default_name())
        except OSError as exc:
            log.warning("report: couldn't build it to show: %s", exc)
            return
        modal(ContentsCard(path, self))


def contents(path: Path) -> list[tuple[str, str]]:
    """(name, what) for each file in the report, in plain words, your note first."""
    rows = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name, size = info.filename, f"{max(1, round(info.file_size / 1024))} KB"
            if name == "note.txt":
                rows.insert(0, ("Your note", f"{info.file_size} characters"))
            elif name.startswith("attachments/picture "):
                rows.append(("Picture " + name.removeprefix("attachments/picture ").split(".")[0], size))
            elif name == "attachments/clip.mp4":
                rows.append(("Clip", f"Screen clip, {size}"))
            elif name == "summary.txt":
                # (Maple, Mac build 21) each system's own words: "macOS version", "Mac, GPU, settings"
                system = {"win32": "Windows build", "darwin": "macOS version"}.get(sys.platform, "Linux distro and version")
                rows.append(("summary.txt", f"Version, {system}, what crashed"))
            elif name == "about.txt":
                rows.append(("about.txt", machine_words("PC, GPU, settings")))
            elif name == "logs/crash.log":
                rows.append(("crash.log", f"Last runs, {size}"))
            elif name == "logs/crash dump.txt":
                rows.append(("Crash dump", machine_words("Where it crashed (the dump itself stays on this PC)")))
            elif name.startswith("logs/sprigcast "):
                rows.append(("Log", f"{name.removeprefix('logs/sprigcast ').removesuffix('.log')}, {size}"))
            elif name.startswith("logs/stream "):
                rows.append(("Stream report", f"{name.removeprefix('logs/stream ').removesuffix('.txt')}, {size}"))
            else:
                rows.append((name, size))
    return rows


class ContentsCard(CardDialog):
    """What's sent: each file, what's hidden, Open the files and Save copy…."""

    def __init__(self, path: Path, parent: QWidget | None = None):
        super().__init__("What's sent", parent, width=480)
        self.path = path
        for name, what in contents(path):
            row = QHBoxLayout()
            left = _label(name)
            left.setFixedWidth(130)
            row.addWidget(left)
            row.addWidget(_label(tr(what), theme.MUTED), 1)
            self.body.addLayout(row)
        hidden = QLabel(tr("Stream keys, passwords, tokens, your name, PC name, email and IP are removed. "
                        "Chat isn't logged."))
        hidden.setWordWrap(True)
        hidden.setStyleSheet(theme.NOTE_STYLE + " padding: 10px 12px;")
        self.body.addWidget(hidden)
        row = QHBoxLayout()
        opener = _link(tr("Open the files"))
        opener.clicked.connect(self._open_files)
        row.addWidget(opener)
        row.addStretch(1)
        self.body.addLayout(row)
        back = self.add_buttons(tr("Back"), tr("Save copy…"))
        back.setFocus()
        for button in self.findChildren(QPushButton):
            if button.text() == tr("Save copy…"):
                button.clicked.disconnect()
                button.clicked.connect(self._save_copy)

    def _open_files(self) -> None:
        folder = self.path.with_suffix("")
        with zipfile.ZipFile(self.path) as z:
            z.extractall(folder)
        open_folder(folder)

    def _save_copy(self) -> None:
        picked, _ = QFileDialog.getSaveFileName(self, tr("Save copy"), str(tester_report.default_folder() /
                                                                        self.path.name), tr("Zip files (*.zip)"))
        if picked:
            import shutil

            shutil.copyfile(self.path, picked)


def sent_card(parent: QWidget | None, report_id: str) -> CardDialog:
    card = CardDialog(tr("Report sent"), parent, width=480)
    card.body.addWidget(_label(tr("Thanks. Report {report_id}.", report_id=report_id)))
    card.add_buttons(tr("OK"), tr("Copy number"))
    for button in card.findChildren(QPushButton):
        if button.text() == tr("Copy number"):
            button.clicked.disconnect()
            button.clicked.connect(lambda: QGuiApplication.clipboard().setText(report_id))
    return card


def saved_card(parent: QWidget | None, path: Path, reveal) -> CardDialog:
    card = CardDialog(tr("Couldn't send"), parent, width=480)
    card.body.addWidget(_label(tr("Saved to your Desktop instead:")))
    card.body.addWidget(_label(path.name, theme.MUTED))
    show = card.add_buttons(tr("Show file"), tr("Close"))
    show.clicked.connect(lambda: reveal(path))
    return card


# The flow ------------------------------------------------------------------------------------------------


class _Sent(QObject):
    """Carries the upload's result from its thread back to the window."""

    done = Signal(str, str)  # report number ("" when it failed), why it failed


def _reveal(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        import subprocess

        subprocess.Popen(["explorer", "/select,", str(path)])
        return
    open_folder(path.parent)


def _pop(card: CardDialog) -> CardDialog:
    """Show a card without holding the window (no .exec()): the canvases, the stream and clicks elsewhere go
    on. It's deleted once closed."""
    card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    card.show()
    return card


def ask(window, crash=None, *, sender=send, show_result: bool = True) -> ReportCard:
    """Show the card, without holding the window: the crash card after a crash froze it 404 and 660 ms on
    the PC while it was run with .exec() (2026-11-18), and read as a new crash. On Send report the zip is built
    and uploaded on a thread of its own (card.upload, which tests join), then a card says how it went."""
    card = ReportCard(window, crash)
    card.upload = None

    def answered(result: int) -> None:
        if not result:
            log.info("report: %s card closed without sending", card.kind())
            return
        card.upload = send_report(window, card.note.toPlainText(), card.include.isChecked(), crash,
                                  sender=sender, show_result=show_result)

    card.finished.connect(answered)
    return _pop(card)


def send_report(window, note: str, include: bool, crash=None, *, sender=send, show_result: bool = True,
                kind: str | None = None, title: str = "", images=(), clip: Path | None = None) -> threading.Thread:
    """Build the report and send it, both on a thread of its own; then say how it went. Send Feedback passes its
    kind (bug, idea, question), title, pictures and clip; the title is the line the inbox lists it by."""
    from types import SimpleNamespace

    kind = kind if kind in KINDS else ("crash" if crash is not None else "problem")
    cause = crash.summary() if crash is not None else " ".join(title.split())[:TITLE_MAX]
    images = list(images)
    # The thread reads a copy: the window may change the garden meanwhile.
    collection = getattr(window, "collection", None)
    source = SimpleNamespace(collection=collection.model_copy(deep=True) if collection is not None else None,
                             plugins_dir=getattr(window, "plugins_dir", None))
    status = getattr(window, "statusBar", None)
    if status is not None:
        status().showMessage(tr("Sending report…"))
    carrier = _Sent(window)
    made: dict = {}

    def finished(report_id: str, why: str) -> None:
        carrier.deleteLater()
        if status is not None:
            status().clearMessage()
        if report_id:
            log.info("report: %s report sent as %s", kind, report_id)
            if show_result:
                _pop(sent_card(window, report_id))
            return
        path = made.get("path")
        if path is None:
            return  # couldn't even be made (logged)
        log.warning("report: couldn't send (%s); saving it to the Desktop", why)
        saved = tester_report.default_folder() / path.name
        try:
            saved.parent.mkdir(parents=True, exist_ok=True)
            import shutil

            shutil.copyfile(path, saved)
        except OSError as exc:
            log.warning("report: couldn't save it either: %s", exc)
            saved = path
        if show_result:
            _pop(saved_card(window, saved, _reveal))

    carrier.done.connect(finished, Qt.ConnectionType.QueuedConnection)

    def upload() -> None:
        folder = Path(tempfile.mkdtemp(prefix="sprigcast-report-"))
        try:
            path = made["path"] = make(folder / tester_report.default_name(), note, include, crash, source,
                                       kind=kind, title=title, images=images, clip=clip)
        except OSError as exc:
            log.warning("report: couldn't make it: %s", exc)
            carrier.done.emit("", str(exc))
            return
        try:
            if sender is send:
                parts = [f"{len(images)} picture{'s' if len(images) != 1 else ''}"] if images else []
                if clip is not None:
                    parts.append("clip")
                report_id = sender(path, kind, cause, note=note, title=title, attached=", ".join(parts))
            else:
                report_id = sender(path, kind, cause)
            why = ""
        except OSError as exc:
            report_id, why = "", str(exc) or exc.__class__.__name__
        carrier.done.emit(report_id, why)

    thread = threading.Thread(target=upload, name="report-upload", daemon=True)
    thread.start()
    return thread


# Send Feedback (V1): what the card shows and attaches ---------------------------------------------------


def _system_short() -> str:
    """'Windows 11', 'macOS 15.8' or 'Ubuntu 24.04': the system in two words, for a chip."""
    import platform

    if sys.platform == "win32":
        try:
            return "Windows 11" if sys.getwindowsversion().build >= 22000 else "Windows 10"
        except AttributeError:
            return "Windows"
    if sys.platform == "darwin":
        return "macOS " + ".".join(platform.mac_ver()[0].split(".")[:2])
    try:
        release = platform.freedesktop_os_release()
        return " ".join(p for p in (release.get("NAME", ""), release.get("VERSION_ID", "")) if p) or "Linux"
    except OSError:
        return "Linux"


def _screen_size() -> str:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return ""
    size, ratio = screen.size(), screen.devicePixelRatio() or 1.0
    return f"{round(size.width() * ratio)}×{round(size.height() * ratio)}"


def _devices(collection) -> str:
    """Up to two cameras or capture cards in the garden, by name ('Facecam MK.2 · HD60 X')."""
    names: list[str] = []
    for source in getattr(collection, "sources", None) or ():
        if getattr(source, "kind", "") != "camera":
            continue
        name = str((source.settings or {}).get("name") or source.name or "").strip()
        if name and name not in names:
            names.append(name)
    return " · ".join(names[:2])


def auto_summary(window=None) -> list[str]:
    """The 'Included automatically' chips: log warnings, system and screen, version, cameras. Cheap: no file reads
    (warnings are counted as they're logged, see logbook.warnings_seen)."""
    from sprigcast.app import logbook

    warnings = logbook.warnings_seen()
    chips = [f"Log · {warnings} Warning" + ("" if warnings == 1 else "s") if warnings else "Log · No Warnings"]
    screen = _screen_size()
    chips.append(_system_short() + (f" · {screen}" if screen else ""))
    chips.append(logbook._version())
    devices = _devices(getattr(window, "collection", None))
    if devices:
        chips.append(devices)
    return chips


def _temp_file(name: str) -> Path:
    return Path(tempfile.mkdtemp(prefix="sprigcast-feedback-")) / name


def grab_screenshot(window, which: str = "window") -> Path | None:
    """A PNG for the report: the SprigCast window as it looks now (the feedback card is a window of its own, so
    it isn't in it), or what's on air in the first shape ("canvas"). In a temporary folder; None if no picture."""
    if which == "canvas":
        from sprigcast.app import screenshot
        from sprigcast.core import workers

        collection = getattr(window, "collection", None)
        canvases = [c for c in getattr(collection, "canvases", None) or () if c.enabled]
        engine = getattr(window, "engine", None)
        if not canvases or engine is None:
            return None
        # On a worker, the window answering meanwhile (a frame can take up to 2 s on a busy PC).
        images = workers.wait_answering(screenshot.grab, engine, [canvases[0].id])
        image = images.get(canvases[0].id)
    else:
        image = window.grab().toImage() if window is not None else None
    if image is None or image.isNull():
        return None
    path = _temp_file(f"SprigCast {which} {datetime.now():%Y-%m-%d %H-%M-%S}.png")
    if not image.save(str(path), "PNG"):
        log.warning("feedback: couldn't save the %s picture", which)
        return None
    return path


class _ClipDone(QObject):
    done = Signal(object)  # Path, or None when it failed


class ScreenClip:
    """A short MP4 of what's on air in the first shape, with the recording's sound, made whether or not anything
    is live. Encoded as streams are (the graphics card's H.264 when there is one); with only the CPU it is 480p
    so an older PC keeps up. stop() ends it early; done(path or None) runs on the window's thread."""

    def __init__(self, window, seconds: float = CLIP_SECONDS, done=None):
        from PySide6.QtCore import QTimer

        from sprigcast.output.recorder import Recorder, resolve_codec, shrink_to

        self.window, self.done, self.path = window, done, None
        self.recorder = None
        collection = getattr(window, "collection", None)
        canvases = [c for c in getattr(collection, "canvases", None) or () if c.enabled]
        self.engine = getattr(window, "engine", None)
        self._carrier = _ClipDone(window if isinstance(window, QObject) else None)
        self._carrier.done.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        if not canvases or self.engine is None:
            QTimer.singleShot(0, lambda: self._finished(None))
            return
        canvas = self.canvas = canvases[0]
        codec = resolve_codec(None, streaming=True)
        size = shrink_to(canvas.width, canvas.height, 480 if codec == "libx264" else 720)
        self.path = _temp_file(f"SprigCast clip {datetime.now():%Y-%m-%d %H-%M-%S}.mp4")
        import time

        try:
            self.recorder = Recorder(self.path, canvas.width, canvas.height, min(int(canvas.fps or 30), 30),
                                     CLIP_KBPS, codec, time.perf_counter(), "mp4", size, tracks=("recording",))
            self.recorder.start()
            self.engine.add_frame_tap(canvas.id, self.recorder.push_frame, self.recorder.gpu_size)
            self.engine.mixer.add_tap(self.recorder.push_audio, self.recorder.tracks)
        except Exception as exc:  # noqa: BLE001 - no clip is a smaller problem than the one being reported
            log.warning("feedback: no screen clip: %s", exc)
            self._untap(self.recorder)
            self.recorder = None
            QTimer.singleShot(0, lambda: self._finished(None))
            return
        log.info("feedback: screen clip started (%s, %d s)", codec, seconds)
        self._timer = QTimer(window if isinstance(window, QObject) else None)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.stop)
        self._timer.start(int(seconds * 1000))

    def _untap(self, rec) -> None:
        if rec is None or self.engine is None:
            return
        try:
            self.engine.remove_frame_tap(self.canvas.id, rec.push_frame)
            self.engine.mixer.remove_tap(rec.push_audio)
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        """Finish now: the file is closed on a thread of its own, then done(path) on the window's thread."""
        rec, self.recorder = self.recorder, None
        if rec is None:
            return
        self._timer.stop()
        self._untap(rec)

        def finish() -> None:
            rec.stop()
            ok = rec.error is None and rec.frames > 0 and self.path.exists()
            if not ok:
                log.warning("feedback: the screen clip didn't work (%s)", rec.error or "no frames")
            self._carrier.done.emit(self.path if ok else None)

        threading.Thread(target=finish, name="feedback-clip", daemon=True).start()

    def _finished(self, path) -> None:
        self._carrier.deleteLater()
        if path is not None:
            log.info("feedback: screen clip ready (%d KB)", max(1, path.stat().st_size // 1024))
        if self.done is not None:
            self.done(path)


def start_clip(window, seconds: float = CLIP_SECONDS, done=None) -> ScreenClip:
    """Record `seconds` of the screen for the report (Record on the card); done(path or None) when it ends."""
    return ScreenClip(window, seconds, done)
