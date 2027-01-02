"""The Phone Screen leaf's pop-up: which phone, how big, and how to switch on USB debugging."""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, combo
from sprigcast.sources import android_screen
from sprigcast.core.lang import tr, tt

BITRATES = ((4000, "4 Mbps"), (8000, "8 Mbps"), (12000, "12 Mbps"), (16000, "16 Mbps"))
HOW_TO = ("Android phones only. Turn on USB debugging once: in Settings, open About phone and tap Build number 7 "
          "times. Then in Developer options, turn on USB debugging. Plug in the phone and tap Allow. An iPhone shares "
          "its screen over Wi-Fi instead: add Phone Screen (Wi-Fi) and share from the SprigCast Companion app.")
HOW_TO_MAC = ("iPhone or iPad: plug it in, unlock it and tap Trust. Android: turn on USB debugging once (Settings, "
              "About phone, tap Build number 7 times, then Developer options), plug it in and tap Allow.")


def _row(label: str, widget: QWidget) -> QHBoxLayout:
    from sprigcast.app.game_dialog import _row as row  # one look for every leaf pop-up's rows

    return row(label, widget)


MAC_LOOK_FOR_S = 30.0  # a Mac's pop-up keeps looking for an iPhone this long after it opens
MAC_LOOK_EVERY_S = 3.0


class AdbDownloadCard(CardDialog):
    """Android Screen's one question when the PC has no adb: download Google's from Google? (Cedar: it isn't
    shipped with SprigCast; it's fetched on request from dl.google.com, with Google's NOTICE.txt kept.)"""

    def __init__(self, parent: QWidget | None = None, download=None):
        super().__init__("Google's adb tool", parent, width=440)
        self._download = download or download_adb
        box = self.section()
        text = QLabel(tr("Android phones need Google's adb tool (about 7\u00a0MB). Download it from Google?"))
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {theme.TEXT}; background: transparent; padding: 2px 4px;")
        box.addWidget(text)
        terms = QLabel(tr("<a href=\"{ADB_TERMS_URL}\" style=\"color: {ACCENT};\">Google's SDK terms</a>", ADB_TERMS_URL=android_screen.ADB_TERMS_URL, ACCENT=theme.ACCENT))
        terms.setOpenExternalLinks(True)
        terms.setStyleSheet("background: transparent; padding: 2px 4px;")
        box.addWidget(terms)
        self.progress = QLabel()
        self.progress.setStyleSheet(f"color: {theme.MUTED}; background: transparent; padding: 2px 4px;")
        self.progress.hide()
        box.addWidget(self.progress)
        self.go_flat(("phone", "slate"))  # (0.8 flat, Hemlock 12-25)
        self.heading.setWordWrap(True)  # (Petal 01-02) Spanish's title was cut
        self.go = self.add_buttons(tr("Download"))
        self.go.clicked.disconnect()
        self.go.clicked.connect(self.start)
        self._state: tuple | None = None  # set by the download thread: ("progress", done, total) / ("done", e)
        self._cancel = False
        self._poll = QTimer(self, interval=100)
        self._poll.timeout.connect(self._look)

    def start(self) -> None:
        self.go.setEnabled(False)
        self.go.setText(tr("Downloading…"))
        self.progress.setText(tr("Starting…"))
        self.progress.show()
        self._cancel = False

        def work() -> None:
            try:
                self._download(lambda done, total: setattr(self, "_state", ("progress", done, total)),
                               lambda: self._cancel)
                self._state = ("done", "")
            except Exception as exc:  # noqa: BLE001 (said on the card: no network, Google unreachable...)
                self._state = ("done", str(exc) or type(exc).__name__)

        threading.Thread(target=work, name="adb download", daemon=True).start()
        self._poll.start()

    def _look(self) -> None:
        state = self._state
        if state is None:
            return
        if state[0] == "progress":
            done, total = state[1], state[2]
            self.progress.setText((tr("{value} of {value2} MB", value=format(done / 1e6, '.1f'), value2=format(total / 1e6, '.1f')) if total else tr("{value} MB", value=format(done / 1e6, '.1f'))))
            return
        self._poll.stop()
        if not state[1]:
            self.accept()
            return
        self.progress.setText(tr("The download didn't finish. Check your internet and try again."))
        self.go.setText(tr("Try again"))
        self.go.setEnabled(True)
        self._state = None

    def reject(self) -> None:
        self._cancel = True
        super().reject()


def download_adb(progress=None, cancelled=lambda: False) -> str:
    """Fetch Google's platform-tools zip over HTTPS and keep adb from it (sources/android_screen.install_adb)."""
    import logging
    import tempfile
    from pathlib import Path

    from sprigcast import update

    home = android_screen.ADB_HOME
    if home is None:
        raise OSError("no place for it")
    with tempfile.TemporaryDirectory() as folder:
        zip_path = Path(folder) / "platform-tools.zip"
        update.download(android_screen.ADB_URL, zip_path, progress, cancelled)
        if cancelled():
            raise OSError("canceled")
        size = zip_path.stat().st_size
        adb = android_screen.install_adb(zip_path, home)
    logging.getLogger(__name__).info("android screen: Google's adb downloaded (%.1f MB from dl.google.com)", size / 1e6)
    return str(adb)


class AndroidScreenDialog(CardDialog):
    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None, lister=None, grab=None):
        super().__init__(tr("Phone Screen"), parent, width=760)
        from sprigcast.app.card import section
        from sprigcast.app.icons import icon
        from sprigcast.app.pick_rows import ComboRows, ComboSegments

        self._phone_icon = icon("phone", theme.TEXT, 16)
        self.settings_in = {**android_screen.DEFAULTS, **settings}
        self._lister = lister or android_screen.list_phones
        self._found: list | None = None
        self._asked = False  # the download card is offered once per pop-up
        self._opened = time.monotonic()

        # (user 2026-12-10 "organize the usb page as well") laid out as the Wi-Fi Phone Screen pop-up: Your Phone and
        # Sound on the left; what SprigCast shows and the Picture on the right
        columns = QHBoxLayout()
        columns.setSpacing(14)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(14)
        right.setSpacing(14)
        columns.addLayout(left, 0)
        columns.addLayout(right, 1)
        self.body.addLayout(columns)
        self.preview_home = right  # add_preview: the Preview heads the right column
        frame, phone = section(tt("Your Phone"))
        frame.setFixedWidth(326)
        left.addWidget(frame)
        self.phone = combo(14)
        self.phone.setAccessibleName(tr("Phone"))
        phone.addWidget(self.phone)
        # (mockup 47) each phone as a tile (its name, and USB under it), Look Again beside them
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.phone_rows = ComboRows(self.phone, lambda i: (self.phone.itemText(i), tr("USB")))
        self.phone_rows.setMinimumWidth(210)  # a phone's whole name ("Galaxy S25 Ultra")
        tiles.addWidget(self.phone_rows, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {theme.MUTED}; background: transparent; padding: 2px 0px;")
        # Room for two lines from the start: the answer comes after the pop-up is up, and the pop-up stays put.
        self.status.setMinimumHeight(self.status.fontMetrics().lineSpacing() * 2 + 4)
        phone.addWidget(self.status)
        self.again = QPushButton(tt("Look again"))
        self.again.setStyleSheet(theme.button_style(17, "9px 18px"))
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.setAutoDefault(False)
        self.again.clicked.connect(self.look)
        self.again.setStyleSheet(theme.button_style(12, "5px 12px"))
        phone.addLayout(tiles)
        phone.addWidget(self.again, 0, Qt.AlignmentFlag.AlignLeft)  # its own line: the tile keeps a phone's whole name

        frame, picture = section(tt("Picture"))
        right.addWidget(frame)
        self.size = combo(8)
        for name, longest in android_screen.SIZES:
            self.size.addItem(name, longest)
        self.size.setCurrentIndex(max(0, self.size.findData(int(self.settings_in.get("longest") or 1280))))
        self.size.hide()
        picture.addLayout(_row(tr("Size"), ComboSegments(self.size, lambda i: self.size.itemText(i).upper())))
        self.bitrate = combo(8)
        for kbps, name in BITRATES:
            self.bitrate.addItem(name, kbps)
        self.bitrate.setCurrentIndex(max(0, self.bitrate.findData(int(self.settings_in.get("bitrate_kbps") or 8000))))
        self.bitrate.hide()
        # (Petal 12-25) 4 | 8 | 12 | 16, the unit outside the pick
        quality = QWidget()
        quality.setStyleSheet("background: transparent;")
        line = QHBoxLayout(quality)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(ComboSegments(self.bitrate, lambda i: self.bitrate.itemText(i).split()[0]))
        unit = QLabel(tr("Mbps"))
        unit.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        line.addWidget(unit)
        picture.addLayout(_row(tr("Quality"), quality))

        from sprigcast.app.live_stage import Switch

        self.trim = Switch()
        self.trim.setChecked(bool(self.settings_in.get("trim", True)))
        self.trim.setAccessibleName(tr("Trim black edges"))
        picture.addLayout(_row(tr("Trim black edges"), tr(self.trim)))
        self.fill = Switch()
        self.fill.setChecked(bool(self.settings_in.get("fill", True)))
        self.fill.setAccessibleName(tr("Fill the canvas"))
        picture.addLayout(_row(tr("Fill the canvas"), tr(self.fill)))

        frame, sound = section(tt("Sound"))
        frame.setFixedWidth(326)
        left.addWidget(frame)
        self.sound = Switch()
        self.sound.setChecked(bool(self.settings_in.get("sound", True)))
        self.sound.setAccessibleName(tr("Phone sound"))
        sound.addLayout(_row(tr("Phone sound"), self.sound))

        self.note = QLabel(tr(HOW_TO_MAC if sys.platform == "darwin" else HOW_TO))
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"{theme.NOTE_STYLE} padding: 10px 14px;")
        self.note.setFixedWidth(326)
        left.addWidget(self.note)
        left.addStretch(1)
        right.addStretch(1)
        self.go_flat(("phone", "green"))  # (0.8 flat, Hemlock 12-25)
        # the two columns meet at one hairline; the how-to is plain words on the pane
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        left.setSpacing(0)
        right.setSpacing(0)
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        columns.insertWidget(1, line)
        self.note.setStyleSheet(f"color: {theme.LABEL}; background: transparent; padding: 12px 20px 12px 20px;")
        self.add_buttons(tr("Save"))
        self._poll = QTimer(self, interval=150)
        self._poll.timeout.connect(self._fill)
        self.look()
        from sprigcast.app.source_preview import add_preview

        add_preview(self, grab, lambda: {})  # the phone's picture as saved: one USB link, so no second one

    def look(self) -> None:
        """Ask adb which phones are plugged in, off the window's thread."""
        self.status.setText(tr("Looking for phones…"))
        self.status.setVisible(True)
        self.again.setEnabled(False)
        self._found = None
        ours = self._lister is android_screen.list_phones

        def work() -> None:  # finding adb too: it walks the disk (0.7-1.1 s on the window's thread, 2026-11-27)
            adb = android_screen.find_adb() if ours else "given"
            found = (self._lister(adb) if ours else self._lister()) if adb else ["no adb"]
            if ours and not adb:  # a Mac's iPhones need no adb
                found = android_screen.list_iphones() or found
            self._found = found

        threading.Thread(target=work, name="android phones", daemon=True).start()
        self._poll.start()

    def _fill(self) -> None:
        if self._found is None:
            return
        self._poll.stop()
        self.again.setEnabled(True)
        found, self._found = self._found, None
        self.phone.clear()
        if found == ["no adb"]:
            self.status.setText(tr("Android phones need Google's adb tool to reach the phone."))
            if not self._asked:
                self._asked = True
                QTimer.singleShot(0, self, self._offer_adb)
            return
        ready = [p for p in found if p["state"] == "device"]
        for p in ready:
            self.phone.addItem(self._phone_icon, p["model"] or p["serial"], p["serial"])
        want = str(self.settings_in.get("serial") or "")
        if want and self.phone.findData(want) >= 0:
            self.phone.setCurrentIndex(self.phone.findData(want))
        # the how-to and the status line only while there's no phone to pick (mockup 47 shows neither)
        self.status.setVisible(not ready)
        self.note.setVisible(not ready)
        if ready:
            self.status.setText(tr("{value} phone{value2} ready", value=len(ready), value2='s' if len(ready) > 1 else ''))
        elif any(p["state"] == "unauthorized" for p in found):
            self.status.setText(tr("Tap Allow on your phone, then Look again."))
        elif sys.platform == "darwin":
            # macOS adds a plugged-in iPhone about 20 s after SprigCast asks for phone screens (Maple, 0.6 build 3:
            # the first look missed it), so the pop-up keeps looking for a while. Behind a USB 2.0 hub an iPhone 14 never
            # offered its screen at all, QuickTime included (Maple).
            self.status.setText(tr("No phone found yet. Unlock your iPhone, tap Trust, and plug it straight into the "
                                   "Mac (not a hub): it can take about 20 seconds to show up. An Android phone needs "
                                   "USB debugging on."))
            if time.monotonic() - self._opened < MAC_LOOK_FOR_S and self._lister is android_screen.list_phones:
                QTimer.singleShot(int(MAC_LOOK_EVERY_S * 1000), self, self._look_again_quietly)
        else:
            # (Hawthorn, build 8: an iPhone plugged into a Windows PC found nothing and read as broken) off a Mac this
            # leaf reads Android phones only; an iPhone goes over Wi-Fi
            self.status.setText(tr("No Android phone found. Plug it in with USB debugging on, then Look again. "
                                   "For an iPhone, add Phone Screen (Wi-Fi) instead."))

    def _look_again_quietly(self) -> None:
        if self.phone.count() == 0 and self._found is None and not self._poll.isActive():
            text = self.status.text()
            self.look()
            self.status.setText(text)

    def _offer_adb(self) -> None:
        from sprigcast.app.modal import modal

        card = AdbDownloadCard(self)
        if modal(card):
            self.look()

    def values(self) -> dict[str, Any]:
        serial = self.phone.currentData() or str(self.settings_in.get("serial") or "")
        return {"serial": serial, "longest": int(self.size.currentData()), "bitrate_kbps": int(self.bitrate.currentData()),
                "sound": self.sound.isChecked(), "trim": self.trim.isChecked(),
                "fill": self.fill.isChecked()}
