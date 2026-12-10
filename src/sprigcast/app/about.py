"""Help → About SprigCast: the sloth, the S logo, the version, the code, the licenses and a tip link.

A V1 card pop-up (card.CardDialog) like the rest of the app: its title, the red ×, and Done.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app.modal import modal
from sprigcast.app import pop_look, theme
from sprigcast.app.support import SITE_URL, SOURCE_URL, TIP_URL
from sprigcast.core.lang import tr, tt

PILL_H = 34  # the About buttons: fully rounded ends
# The height goes in the style too: the app's QPushButton min-height (18 px) wins over setFixedHeight and
# squeezed these to 22 px, where a 17 px radius is too big and Qt draws square corners (user 2026-11-25).
PILL = f"min-height: {PILL_H - 2}px; max-height: {PILL_H - 2}px;"
NOTICES = "THIRD-PARTY-NOTICES.txt"  # written next to python.exe by packaging/notices.py


def notices_path() -> Path | None:
    """The installed copy's list of bundled software and their licenses; None when running from source."""
    path = Path(sys.base_prefix) / NOTICES
    return path if path.is_file() else None


def licenses_url() -> str:
    path = notices_path()
    return QUrl.fromLocalFile(str(path)).toString() if path else SOURCE_URL


def about_page() -> QWidget:
    from sprigcast import build_label, display_version
    from sprigcast.app.empty import ArtPicture
    from sprigcast.app.main import brand_mark

    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(24, 4, 24, 4)
    layout.setSpacing(8)
    layout.addWidget(ArtPicture("welcome", 260), 0, Qt.AlignmentFlag.AlignHCenter)

    name_row = QHBoxLayout()
    name_row.setSpacing(10)
    name_row.addStretch(1)
    mark = QLabel()
    mark.setObjectName("aboutMark")
    mark.setPixmap(brand_mark().pixmap(40, 40))
    name_row.addWidget(mark)
    name = QLabel(tr("SprigCast"))
    name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 24px; font-weight: 900;")
    name_row.addWidget(name)
    version = QLabel(display_version())
    version.setObjectName("aboutVersion")
    version.setStyleSheet(f"color: {theme.LABEL}; font-size: 14px; font-weight: 700; padding-top: 6px;")
    name_row.addWidget(version)
    name_row.addStretch(1)
    layout.addLayout(name_row)
    label = build_label()
    if label != display_version():  # a test build: its run number and commit, for reports
        words = label.removeprefix(display_version()).strip().capitalize()
        from sprigcast import build_stamp
        from sprigcast.update import private_copy

        stamp = build_stamp()
        if stamp and private_copy(stamp):  # (Dew's V1 check) not the run's long id: "Private build (dc708bf)"
            commit = str(stamp.get("commit") or "").strip()
            name = str(stamp.get("name") or "").strip()  # Pollen's build_name, e.g. "V1 build 6" (#1184)
            words = (name or tt("Private build")) + (f" ({commit})" if commit else "")
        build = QLabel(words)
        build.setObjectName("aboutBuild")
        build.setAlignment(Qt.AlignmentFlag.AlignCenter)
        build.setStyleSheet(pop_look.NOTE)
        layout.addWidget(build)

    for name_, text, style in (
        ("aboutTagline", "One show, every shape: stream and record horizontal and vertical at once.", pop_look.BODY),
        ("aboutLicense", "Open source under the GPL 3.0 or later.", pop_look.NOTE),
        *((("aboutAsio", "ASIO is a trademark of Steinberg Media Technologies GmbH.", pop_look.NOTE),)
          if sys.platform == "win32" else ()),
    ):
        line = QLabel(tr(text))
        line.setObjectName(name_)
        line.setWordWrap(True)
        line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        line.setStyleSheet(style)
        layout.addWidget(line)

    def link(name_: str, url: str, text: str) -> QPushButton:
        button = QPushButton(tt(text))  # a rounded SprigCast button that opens the page
        button.setObjectName(name_)
        button.setToolTip(url)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(PILL_H)
        button.setStyleSheet(theme.button_style(radius=PILL_H // 2 - 1, padding="0 18px",
                                                extra=PILL + f"font-size: {pop_look.BODY_PX}px; font-weight: 800;"))
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        return button

    links = QHBoxLayout()  # one row, evenly spaced, instead of three lines with gaps between them
    links.setContentsMargins(0, 4, 0, 0)
    links.setSpacing(10)
    links.addStretch(1)
    links.addWidget(link("aboutLink", SITE_URL, "Website"))
    links.addWidget(link("aboutLicenses", licenses_url(), "Licenses"))
    links.addWidget(link("aboutTip", TIP_URL, "Support SprigCast"))
    links.addStretch(1)
    layout.addLayout(links)
    layout.addStretch(1)  # any spare height goes below, not between the lines
    page.setMinimumWidth(380)
    return page


def show_about(parent: QWidget | None = None) -> None:
    from sprigcast.app.card import CardDialog

    dialog = CardDialog("About SprigCast", parent, width=540)
    dialog.add_close()
    dialog.body.addWidget(about_page())
    dialog.done_button = dialog.add_buttons("Done", None)
    modal(dialog)
