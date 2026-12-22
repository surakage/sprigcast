"""Why a phone may not reach this PC, said where phones are linked (Tools → Phone Companion and the Phone leaf's
pop-up): Windows Firewall or a Public network, each with its one-click fix, and a VPN on this PC.

Only what was found is said. Asking Windows takes a second or two, so it runs on a worker; a phone that connects
hides the note.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr


class ReachNote(QWidget):
    """Hidden until there's something to say: refresh(connected) as often as the window likes."""

    def __init__(self, ports: Callable[[], list[int]], parent: QWidget | None = None):
        super().__init__(parent)
        self._ports = ports  # what the firewall fix lets in
        self.verdict = None  # firewall.look's Future, then its Verdict
        self.vpn = False
        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        self.words = QLabel()
        self.words.setObjectName("reachWords")
        self.words.setWordWrap(True)
        self.words.setStyleSheet(f"QLabel#reachWords {{ {theme.NOTE_STYLE} padding: 10px 14px; }}")
        box.addWidget(self.words)
        self.fix = QPushButton()
        self.fix.setStyleSheet(theme.button_style(12, "5px 12px"))
        self.fix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fix.setAutoDefault(False)
        self.fix.clicked.connect(self._fix)
        box.addWidget(self.fix, 0, Qt.AlignmentFlag.AlignLeft)
        self.hide()

    def look(self) -> None:
        """Ask once (the window opened)."""
        from sprigcast.app.phone_server import vpn_on

        self.vpn = vpn_on()
        if sys.platform == "win32":
            from sprigcast.app import firewall
            from sprigcast.core import workers

            self.verdict = workers.run(firewall.look, name="firewall-look")

    def refresh(self, connected: bool) -> None:
        verdict = self.verdict
        if verdict is not None and hasattr(verdict, "done"):
            if not verdict.done():
                return
            self.verdict = verdict = verdict.result() if verdict.exception() is None else None
        walled = verdict is not None and verdict.trouble
        words = fix = ""
        if connected:  # a phone that connects says enough
            pass
        elif walled and verdict.public:
            words = tr("Windows treats this network as Public, so phones can't reach this PC. Set this "
                       "network to Private in Windows' network settings (your home Wi-Fi or cable).")
            fix = tr("Open network settings")
        elif walled:
            words = tr("Windows Firewall is keeping phones out of SprigCast (the Allow access box was "
                       "probably closed once). Let them in on your home network: Windows asks first.")
            fix = tr("Allow phones")
        elif self.vpn:
            words = tr("A VPN is on here, and some VPNs keep phones out. If your phone can't connect, allow local "
                       "network devices in the VPN's settings, or pause it.")
        self.words.setText(words)
        self.fix.setText(fix)
        self.fix.setVisible(bool(fix))
        self.setVisible(bool(words))

    def _fix(self) -> None:
        verdict = self.verdict
        if verdict is None or hasattr(verdict, "done"):
            return
        if verdict.public:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl("ms-settings:network-status"))
            return
        from sprigcast.app import firewall
        from sprigcast.core import workers

        if firewall.allow(self._ports()):
            self.words.setText(tr("Asked Windows to let phones in. Try your phone again once it's done."))
            self.fix.hide()
            self.verdict = workers.run(look_after, name="firewall-look")


def look_after():
    """Windows' answer again, once the allow had a moment to run."""
    from sprigcast.app import firewall

    time.sleep(4.0)
    return firewall.look()
