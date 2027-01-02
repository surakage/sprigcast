"""Web panels: your own web pages (an activity feed, alerts, Streamer.bot) as panels (app/panels.py).

Chat isn't one of these: the built-in Chat panel (app/chat_panel.py) reads your chats natively or
shows a chat link itself, so chat never needs a second panel.

The list lives in QSettings ("docks/custom") as JSON. A dock's page is only opened the first time the panel is
shown, in SprigCastPages (CEF, app/cef_pages.py) like every web page, so having none costs nothing. Pages share
SprigCastPages' saved profile, so signing in to Twitch once is remembered.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import asdict, dataclass

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)
SETTINGS_KEY = "docks/custom"
PREFIX = "custom:"  # panel key prefix, so saved panels remember where each one sits

# Ready-made pages: label -> (dock name, URL with {channel}).
PRESETS = {
    "Twitch activity feed": ("Activity", "https://dashboard.twitch.tv/popout/u/{channel}/stream-manager/activity-feed"),
    "Twitch quick actions": ("Quick actions", "https://dashboard.twitch.tv/popout/u/{channel}/stream-manager/quick-actions"),
    "Custom page": ("", ""),
}


@dataclass
class CustomDock:
    id: str
    name: str
    url: str


def load() -> list[CustomDock]:
    try:
        raw = json.loads(str(QSettings().value(SETTINGS_KEY, "[]") or "[]"))
        return [CustomDock(**d) for d in raw if d.get("name") and d.get("url")]
    except (ValueError, TypeError):
        return []


def save(docks: list[CustomDock]) -> None:
    QSettings().setValue(SETTINGS_KEY, json.dumps([asdict(d) for d in docks]))


def normalise_url(text: str) -> str:
    text = text.strip()
    if text and not re.match(r"^[a-z][a-z0-9+.-]*://", text, re.I):
        text = "https://" + text
    return text


def preset_url(preset: str, channel: str) -> str:
    return PRESETS[preset][1].format(channel=channel.strip().lower()) if channel.strip() else ""


def _cef_host():
    """SprigCastPages' host (app/browser_helper.RemoteHost): web panels are pages there too."""
    from sprigcast.sources import browser

    host = browser._host
    return host if getattr(host, "cef", None) is not None else None


_panels_made = 0


def web_engine_available() -> bool:
    """Can web panels open? SprigCastPages is there."""
    from sprigcast.app import cef_pages

    return cef_pages.helper_path() is not None


class WebDockBody(QWidget):
    """Holds the page. The page is opened the first time the panel is shown, never before: a page in
    SprigCastPages, shown by a CefView (app/cef_view.py) that follows the panel's size."""

    def __init__(self, url: str):
        super().__init__()
        self.url = url
        self.view = None
        self._cef = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = QLabel(tr("Loading…"))
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setStyleSheet(f"color: {theme.MUTED}")
        self._layout.addWidget(self.placeholder)

    def ensure_loaded(self) -> None:
        if self.view is not None:
            return
        host = _cef_host()
        if host is None:
            self.placeholder.setText(tr("Web panels need SprigCast's page helper, which isn't installed."))
            return
        self._load_on_cef(host)

    def _load_on_cef(self, host) -> None:
        from sprigcast.app.cef_view import CefView

        global _panels_made
        _panels_made += 1
        self._cef = host
        self._cef_id = f"panel-{_panels_made}"
        self._cef_size = (max(1, self.width()), max(1, self.height()), self.devicePixelRatioF())
        self.view = CefView(host, self._cef_id, follow=True, on_resize=self._cef_resized, parent=self)
        self._layout.removeWidget(self.placeholder)
        self.placeholder.hide()
        self._layout.addWidget(self.view)
        self.destroyed.connect(lambda *_a, host=host, page=self._cef_id: host.close(page))
        if self.url and self.url != "about:blank":
            self._cef_open()

    def _cef_settings(self) -> dict:
        w, h, scale = self._cef_size
        return {"url": self.url, "width": w, "height": h, "scale": scale, "panel": True}

    def _cef_open(self) -> None:
        self._cef.open(self._cef_id, self._cef_settings())

    def _cef_resized(self, w: int, h: int, scale: float) -> None:
        if (w, h, scale) == self._cef_size:
            return
        self._cef_size = (w, h, scale)
        if self.url and self.url != "about:blank":
            self._cef_open()

    def set_url(self, url: str) -> None:
        self.url = url
        if self._cef is not None:
            self._cef_open()

    def reload(self) -> None:
        if self._cef is not None:
            self._cef.reload(self._cef_id)


class CustomDocksDialog(CardDialog):
    """Add, rename, re-point and remove web panels."""

    def __init__(self, docks: list[CustomDock], parent: QWidget | None = None):
        super().__init__("Web panels", parent, width=700)
        from sprigcast.app.card import combo, section
        from sprigcast.app.settings_dialog import FORM_STYLE, _form, _name
        from sprigcast.app.states_dialog import LIST_STYLE

        self.setStyleSheet(FORM_STYLE)
        self.docks = [CustomDock(**asdict(d)) for d in docks]
        root = self.body
        body = QHBoxLayout()
        body.setSpacing(16)
        self.list = QListWidget()
        self.list.setStyleSheet(LIST_STYLE)
        self.list.setFixedHeight(190)
        self.list.currentRowChanged.connect(self._show)
        panels, panels_box = section(tt("Panels"), 10)
        panels_box.addWidget(self.list)
        # (Dew's sweep 46) an empty list says what to do, and the Panel side waits until one is picked
        self.empty = QLabel(tr("No panels yet. Add one to keep a web page, like your activity feed, beside Live."))
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"color: {theme.MUTED}; padding: 12px;")
        panels_box.addWidget(self.empty, 1)
        body.addWidget(panels, 1)
        details, details_box = section(tt("Panel"), 10)
        form = _form()
        details_box.addLayout(form)
        self.form = form
        self.pick_note = QLabel(tr("Pick a panel on the left, or add one."))
        self.pick_note.setWordWrap(True)
        self.pick_note.setStyleSheet(f"color: {theme.MUTED};")
        details_box.addWidget(self.pick_note)
        details_box.addStretch(1)
        self.preset = combo()
        for preset in PRESETS:
            self.preset.addItem(tr(preset), preset)  # shown in the chosen language, kept by its English name
        self.preset.currentIndexChanged.connect(lambda _i: self._preset_changed(self.preset.currentData()))
        self.channel = QLineEdit()
        self.channel.setPlaceholderText(tr("Your Twitch name"))
        self.channel.textEdited.connect(self._channel_edited)
        self.name = QLineEdit()
        self.name.textEdited.connect(self._edited)
        self.url = QLineEdit()
        self.url.setPlaceholderText(tr("https://…"))
        self.url.textEdited.connect(self._edited)
        form.addRow(_name(tr("Page")), self.preset)
        form.addRow(_name(tr("Channel")), self.channel)
        form.addRow(_name(tr("Panel name")), self.name)
        form.addRow(_name(tr("URL")), self.url)
        body.addWidget(details, 2)
        root.addLayout(body)
        row = QHBoxLayout()
        row.setSpacing(8)
        add = QPushButton(tt("+ Add panel"))
        add.clicked.connect(self._add)
        self.remove = QPushButton(tt("Remove"))
        self.remove.clicked.connect(self._remove)
        for button in (add, self.remove):
            button.setStyleSheet(theme.button_style(15, "7px 14px"))
            button.setAutoDefault(False)
            row.addWidget(button)
        # (user 2026-12-02: Remove buttons are red) (Dew, build 18, G7) with no panel it looked pressable as a pale
        # red pill: off, it goes quiet like every other button that's off
        self.remove.setStyleSheet(theme.REMOVE_PILL + f"QPushButton:disabled {{ background: transparent;"
                                  f" color: {theme.MUTED}; border: 1px solid {theme.BUTTON_OFF_EDGE}; }}")
        row.addStretch(1)
        panels_box.addLayout(row)
        self.ok = self.add_buttons(tr("Save"))
        self._loading = False
        self._refill()

    def _refill(self, select: int = 0) -> None:
        self._loading = True
        self.list.clear()
        for d in self.docks:
            self.list.addItem(QListWidgetItem(d.name))
        self._loading = False
        if self.docks:
            self.list.setCurrentRow(min(select, len(self.docks) - 1))
        self._show(self.list.currentRow())

    def _current(self) -> CustomDock | None:
        row = self.list.currentRow()
        return self.docks[row] if 0 <= row < len(self.docks) else None

    def _show(self, row: int) -> None:
        dock = self._current()
        for widget in (self.preset, self.channel, self.name, self.url, self.remove):
            widget.setEnabled(dock is not None)
        if dock is None:
            log.info("web panels: %s, so Remove is off", "none yet" if not self.docks else "none picked")
        for i in range(self.form.rowCount()):
            self.form.setRowVisible(i, dock is not None)
        self.pick_note.setVisible(dock is None)
        self.list.setVisible(bool(self.docks))
        self.empty.setVisible(not self.docks)
        if dock is None:
            return
        self._loading = True
        self.name.setText(dock.name)
        self.url.setText(dock.url)
        self.preset.setCurrentIndex(self.preset.findData("Custom page"))
        for label, (_, pattern) in PRESETS.items():
            m = re.fullmatch(re.escape(pattern).replace(re.escape("{channel}"), "([^/]+)"), dock.url) if pattern else None
            if m:
                self.preset.setCurrentIndex(self.preset.findData(label))
                self.channel.setText(m.group(1))
                break
        self.channel.setEnabled(self.preset.currentData() != "Custom page")
        self._loading = False

    def _add(self) -> None:
        self.docks.append(CustomDock(uuid.uuid4().hex[:8], "Activity", ""))
        self._refill(len(self.docks) - 1)
        self.preset.setCurrentIndex(self.preset.findData("Twitch activity feed"))
        self._preset_changed("Twitch activity feed")
        self.channel.setFocus()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.docks):
            del self.docks[row]
            self._refill(row)

    def _preset_changed(self, label: str) -> None:
        if self._loading or self._current() is None:
            return
        self.channel.setEnabled(label != "Custom page")
        name, _ = PRESETS[label]
        if name:
            self.name.setText(name)
            self.url.setText(preset_url(label, self.channel.text()))
        self._edited()

    def _channel_edited(self) -> None:
        if self.preset.currentData() != "Custom page":
            self.url.setText(preset_url(self.preset.currentData(), self.channel.text()))
        self._edited()

    def _edited(self) -> None:
        dock = self._current()
        if dock is None or self._loading:
            return
        dock.name = self.name.text().strip() or "Dock"
        dock.url = normalise_url(self.url.text())
        self.list.currentItem().setText(dock.name)

    def result_docks(self) -> list[CustomDock]:
        return [d for d in self.docks if d.url]


def apply(window, docks: list[CustomDock]) -> None:
    """Make window's web panels match `docks`: add new ones (shown on Live), update changed ones,
    remove deleted ones."""
    from sprigcast.app.panels import Panel

    panels = window.panels
    current = {key[len(PREFIX):]: panel for key, panel in panels.panels.items() if key.startswith(PREFIX)}
    wanted = {d.id: d for d in docks}
    for dock_id in current:
        if dock_id not in wanted:
            panels.remove(PREFIX + dock_id)
    for spec in docks:
        panel = current.get(spec.id)
        if panel is None:
            body = WebDockBody(spec.url)
            panels.add(Panel(PREFIX + spec.id, spec.name, body, on_show=body.ensure_loaded), shown_in=("live",))
        else:
            if panel.title != spec.name:
                panel.title = spec.name
                panels.refresh()
            if panel.widget.url != spec.url:
                panel.widget.set_url(spec.url)
    save(docks)
