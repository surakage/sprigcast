"""The Settings pages that are plain cards of rows (0.7): My Setup, General, Look, Hotkeys, Connections, Updates and
Video's This PC. Each is short tabs, and a tab is made when it's first opened. A tab that was made saves itself
(_saves); one never opened still matches what's saved, so it's left alone.

Mixed into settings_window.SettingsWindow, which has the rail, the search and the Save, Apply and Close row."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import autostart, priority, theme
from sprigcast.app import message as msgbox
from sprigcast.app.live_stage import Switch
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_parts import ROW_GAP, SetRow, rows_card
from sprigcast.core import systems
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

HOTKEY_KINDS = (("all", "All"), ("stream", "Stream"), ("blooms", "Blooms"), ("sound", "Sound"), ("plugins", "Plugins"))


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def _switch(on: bool, tip: str = "") -> Switch:
    switch = Switch()
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    switch.setChecked(bool(on))
    if tip:
        switch.setToolTip(tr(tip))
    return switch


def _pill(text: str, colors: str = "") -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.SMALL_PILL_STYLE + colors)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def _snug(combo: QComboBox) -> QComboBox:
    from sprigcast.app.card import snug_combo

    snug_combo(combo)
    return combo


def _note(text: str, more: str = "") -> QLabel:
    """One short line; `more`: the whole of it, on hover."""
    label = QLabel(tr(text))
    label.setToolTip(tr(more) if more else "")
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
    return label


class _TierLabel(QLabel):
    """This PC's tier, read again each time it's shown: Optimize run after the page was made left it saying
    "(not optimized yet)" until a restart (Ubuntu VM, build 32, Dew row 178)."""

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        from sprigcast.app import lowend

        stored = lowend.stored_tier()
        if stored:
            self.setText(tr(lowend.TIERS[stored]))
            self.setToolTip("")


class SimplePages:
    """What SettingsWindow's plain pages are made of."""

    # My Setup ----------------------------------------------------------------------

    def _setup_page(self, control) -> QWidget:
        from sprigcast.app.lowend import recordings_folder
        from sprigcast.app.settings_home import SetupPage

        self.setup_page = SetupPage(self.collection, recordings_folder(self.collection), control, host=self)
        self._saves["My Setup", "Sound"] = self.setup_page.apply_sound
        self.setup_page.opened.connect(self.open_tab)
        if hasattr(self, "_optimize"):  # This Computer's Optimize Now (it opens once Settings closes)
            self.setup_page.optimize.connect(self._optimize)
        return self.setup_page

    # General -----------------------------------------------------------------------

    # Settings 0.8 (Petal's plan, user OK 2026-12-23: "one page per job"): General's five jobs went to their own
    # pages. Each part keeps its own save; a part moved keeps its widgets and its words.

    def _app_page(self) -> QWidget:
        """App: how SprigCast starts, its updates, and your data (General's Startup, Privacy and Backup + Updates)."""
        return self._short_tabs("App", (("Startup", self._startup_part), ("Updates", self._updates_and_about),
                                        ("Your Data", self._your_data_part)))

    def _building_page(self) -> QWidget:
        """Building: snapping, what shows on the canvas, projectors (was General › Editing)."""
        return self._short_tabs("Building", (("Building", self._editing_part),))

    def _performance_page(self) -> QWidget:
        """Performance: this computer, while you're live, screen capture and All the Numbers (was Video › This PC)."""
        return self._short_tabs("Performance", (("Performance", self._this_pc_part),))

    def _startup_part(self) -> QWidget:
        from PySide6.QtWidgets import QSystemTrayIcon

        from sprigcast.app import tray
        from sprigcast.app.settings_window import CardColumns, _FitCombo
        from sprigcast.core import lang

        q = QSettings()
        on_windows, mac = sys.platform == "win32", sys.platform == "darwin"
        self.start_with_windows = _switch(
            autostart.enabled(), "When Windows starts it, SprigCast always opens minimized to the taskbar" if on_windows
            else "Started this way, SprigCast opens minimized")
        self.start_with_windows.setEnabled(autostart.supported())
        self.start_minimized = _switch(q.value(autostart.START_MINIMIZED, False, type=bool))
        start_row = SetRow("Open SprigCast", self.start_with_windows)
        starts = rows_card("When your PC starts", start_row, SetRow("Start minimized", self.start_minimized))
        if not autostart.supported():
            start_row.hide()

        # (user 2026-12-18: each system's own words) a Mac calls the tray its menu bar
        self.tray_close = _switch(q.value(tray.CLOSE_TO, False, type=bool),
                                  "The window's × hides it and SprigCast keeps running. Quit is on its menu bar icon."
                                  if mac else
                                  "The window's × hides it and SprigCast keeps running. Quit is on the tray icon.")
        self.tray_show = _switch(tray.wanted())
        self.tray_minimize = _switch(q.value(tray.MINIMIZE_TO, False, type=bool),
                                     "With Start minimized, SprigCast starts there")
        minimize_row = SetRow("Minimize to the menu bar" if mac else "Minimize to the tray", self.tray_minimize)
        closes = rows_card("When you close it",
                           SetRow("Keep running in the menu bar" if mac else "Keep running in the tray", self.tray_close),
                           SetRow("Show in the menu bar" if mac else "Show in the tray", self.tray_show), minimize_row)
        kept = self._tray_kept = {}  # what the two were before the tray was switched off

        def tray_on(on: bool) -> None:
            # Without the tray icon there's nowhere to go: the two show as off, and come back as they were
            # when it's on again.
            for tick in (self.tray_minimize, self.tray_close):
                if on:
                    tick.setChecked(kept.pop(tick, tick.isChecked()))
                else:
                    kept[tick] = tick.isChecked()
                    tick.setChecked(False)
                tick.setEnabled(on)

        self.tray_show.toggled.connect(tray_on)
        tray_on(self.tray_show.isChecked())
        if not QSystemTrayIcon.isSystemTrayAvailable():
            # (Lichen, build 19 Ubuntu) GNOME shows no tray icons on its own: say why the three do nothing
            for tick in (self.tray_show, self.tray_minimize, self.tray_close):
                tick.setEnabled(False)
            closes.layout().addWidget(_note("No Tray on This Desktop",
                                            "This desktop has no tray. On GNOME, turn on the AppIndicator extension, "
                                            "then open Settings again."))


        # (Settings 0.8) the Features card's two switches live with what they turn on: Clips On on Recording ›
        # Clips, Virtual Camera On on Canvas › Virtual Camera
        page = CardColumns()
        for card in (starts, closes):
            page.add(card)
        self._saves["App", "Startup"] = self._save_startup
        return page

    def _save_startup(self) -> None:
        from sprigcast.app import tray
        from sprigcast.core import lang

        settings = QSettings()
        settings.setValue(tray.SHOW, self.tray_show.isChecked())
        for key, tick in ((tray.MINIMIZE_TO, self.tray_minimize), (tray.CLOSE_TO, self.tray_close)):
            settings.setValue(key, self._tray_kept.get(tick, tick.isChecked()))  # kept for when the tray is back
        settings.setValue(autostart.START_MINIMIZED, self.start_minimized.isChecked())
        if autostart.supported() and self.start_with_windows.isChecked() != autostart.enabled():
            try:
                autostart.set_enabled(self.start_with_windows.isChecked())
            except OSError as exc:
                msgbox.warning(self, tr("Startup"), tr("That couldn't be changed: {exc}", exc=exc))

    def _going_live_part(self) -> QWidget:
        from sprigcast.app import settings_window as sw

        q = QSettings()
        self.confirm_go_live = _switch(q.value(sw.CONFIRM_GO_LIVE, False, type=bool))
        self.confirm_stream = _switch(sw.confirm_enabled(sw.CONFIRM_STREAM))
        self.confirm_recording = _switch(sw.confirm_enabled(sw.CONFIRM_RECORDING))
        ask = rows_card("Ask me first", SetRow("Before going live", self.confirm_go_live),
                        SetRow("Before ending the stream", self.confirm_stream),
                        SetRow("Before stopping a recording", self.confirm_recording))
        # Going live and recording together (user 2026-12-02): only here, not on the Recording page.
        self.record_with_live = _switch(self.collection.recording.record_when_live,
                                        "Recording starts with the stream and stops when it ends.")
        self.record_with_live.toggled.connect(lambda _on: self.say_record_with_live())
        # (Dew's settings review 12-23) "Instant replay" here and "Clips" on the Recording page were one thing: one name
        self.replay_on_live = _switch(q.value(sw.REPLAY_ON_LIVE, False, type=bool),
                                      "Keeps your last seconds ready, so Save Replay makes a clip (Recording › Clips)")
        self.keep_recording = _switch(q.value(sw.KEEP_RECORDING, False, type=bool),
                                      "With Recording on: it carries on when the stream ends")
        also = rows_card("Also start", SetRow("Recording", self.record_with_live),
                         SetRow("Clips", self.replay_on_live),
                         SetRow("Keep recording after the stream", self.keep_recording))
        page = sw.CardColumns()
        page.add(ask)
        page.add(also)
        from sprigcast.app import output_page

        # (Settings 0.8, user OK 12-23) the stream delay is about when viewers see it: here, not with the picture
        delay, self.stream_delay, self.delay_quick = output_page.delay_card(self.streaming)
        # (Dew 12-23) the seconds box: with Expert, and always for a delay none of the picks is (37 s lights none)
        unusual = lambda: self.stream_delay.value() not in dict(output_page.DELAY_PICKS)  # noqa: E731
        self.experts.add(self.stream_delay, keep=unusual)
        self.stream_delay.setVisible(self.experts.on or unusual())  # (add only hides: it was measured hidden)
        page.add(delay, wide=True)

        def save() -> None:
            settings = QSettings()
            if not self.streaming:
                settings.setValue(output_page.STREAM_DELAY, self.stream_delay.value())
            self.collection.recording.record_when_live = self.record_with_live.isChecked()
            for key, tick in ((sw.CONFIRM_STREAM, self.confirm_stream), (sw.CONFIRM_RECORDING, self.confirm_recording),
                              (sw.CONFIRM_GO_LIVE, self.confirm_go_live), (sw.KEEP_RECORDING, self.keep_recording),
                              (sw.REPLAY_ON_LIVE, self.replay_on_live)):
                settings.setValue(key, tick.isChecked())

        self._saves["Going Live", "Start and Stop"] = save
        return page

    def _editing_part(self) -> QWidget:
        from sprigcast.app import projector
        from sprigcast.app import settings_window as sw
        from sprigcast.app.preview import (
            KEEP_SIZE_KEY,
            OVERFLOW_KEY,
            keep_original_size_setting,
            set_show_samples,
            show_overflow_setting,
            show_samples_setting,
            snap_settings,
        )

        now = snap_settings()
        self.snap_on = _switch(now["enabled"], "Hold Ctrl while dragging to place a part without snapping")
        self.snap_distance = QComboBox()
        self.snap_distance.setToolTip(tr("How close a part comes before it snaps"))
        for px in sw.SNAP_DISTANCES:
            self.snap_distance.addItem(tr("{px} px", px=px), float(px))
        near = min(sw.SNAP_DISTANCES, key=lambda px: abs(px - now["distance"]))
        self.snap_distance.setCurrentIndex(sw.SNAP_DISTANCES.index(near))
        self.snap_to = {key: _switch(now[key]) for key in ("edges", "sources", "center")}
        snapping = rows_card("Snapping", SetRow("Snap", self.snap_on), SetRow("Distance", _snug(self.snap_distance)),
                             *(SetRow(label, self.snap_to[key]) for key, label in
                               (("edges", "Edges"), ("sources", "Parts"), ("center", "Center"))))

        def follow(on: bool) -> None:
            for box in (self.snap_distance, *self.snap_to.values()):
                box.setEnabled(on)

        self.snap_on.toggled.connect(follow)
        follow(self.snap_on.isChecked())

        self.projector_on_top = _switch(projector.on_top(), "Projector windows stay above other windows")
        self.projector_hide_pointer = _switch(projector.hide_pointer(), "On full-screen projectors")
        self.projector_reopen = _switch(projector.reopen(), "The projectors open when you close SprigCast come back "
                                                            "when it starts")
        popouts = rows_card("Projectors", SetRow("Always on top", self.projector_on_top),
                            SetRow("Hide the mouse pointer", self.projector_hide_pointer),
                            SetRow("Reopen next time", self.projector_reopen))
        self.show_overflow = _switch(show_overflow_setting(),
                                     "In Build, the parts of things hanging off the canvas are drawn hatched")
        self.show_samples = _switch(show_samples_setting(),
                                    "In an open sprig, plugins with nothing to show yet are drawn as a faded sample. "
                                    "Off: they show only when they pop up, or while picked.")
        drawn = rows_card("On the Canvas", SetRow("Show Outside the Canvas", self.show_overflow),
                          SetRow("Plugin samples", self.show_samples))
        self.keep_original_size = _switch(keep_original_size_setting(),
                                          "Off: new cameras, captures and screens come in as big as fits the canvas. "
                                          "On: they come in at the size they're read, and only shrink to fit.")
        new_leaves = rows_card("New Sprigs", SetRow("Keep Original Size", self.keep_original_size))
        page = sw.CardColumns()
        for card in (snapping, popouts, drawn, new_leaves):
            page.add(card)

        def save() -> None:
            settings = QSettings()
            settings.setValue("editing/snap", self.snap_on.isChecked())
            settings.setValue("editing/snap_distance", self.snap_distance.currentData())
            for key, tick in self.snap_to.items():
                settings.setValue(f"editing/snap_{key}", tick.isChecked())
            settings.setValue(OVERFLOW_KEY, self.show_overflow.isChecked())
            settings.setValue(KEEP_SIZE_KEY, self.keep_original_size.isChecked())
            set_show_samples(self.show_samples.isChecked())
            settings.setValue(projector.HIDE_POINTER, self.projector_hide_pointer.isChecked())
            settings.setValue(projector.ON_TOP, self.projector_on_top.isChecked())
            settings.setValue(projector.REOPEN, self.projector_reopen.isChecked())

        self._saves["Building", "Building"] = save
        return page

    def _language_card(self) -> QWidget:
        """(0.8) Language, on Look: how SprigCast reads, beside how it looks."""
        from sprigcast.app.settings_window import _FitCombo
        from sprigcast.core import lang

        q = QSettings()
        self.language = _FitCombo()
        self.language.setObjectName("languagePick")
        for code, name in lang.LANGUAGES.items():  # each by its own name, so anyone finds theirs
            self.language.addItem(name, code)
        saved = str(q.value(lang.KEY, lang.chosen()) or lang.ENGLISH)
        self.language.setCurrentIndex(max(0, self.language.findData(saved)))
        language = rows_card("Language", SetRow("Language", self.language))

        def save() -> None:
            QSettings().setValue(lang.KEY, self.language.currentData() or lang.ENGLISH)

        self._saves["Look", "Language"] = save
        return language

    def _capture_card(self) -> QWidget:
        """(0.8) Screen Capture, on Performance: Hide SprigCast From Capture (Windows' own window setting)."""
        from sprigcast.app import privacy

        self.hide_from_capture = _switch(privacy.hidden(), "Display captures and screen sharing leave out SprigCast's "
                                                           "own windows.\nProjectors still show.")
        self.hide_from_capture.setEnabled(privacy.supported())
        on_screen = rows_card("Screen capture", SetRow("Hide SprigCast from capture", self.hide_from_capture))
        if not privacy.supported():  # Windows' own window setting. Only ever hidden here: shown before it has a
            on_screen.hide()  # parent, Windows flashed it as a window of its own (Dew, build 15)

        def save() -> None:
            QSettings().setValue(privacy.HIDE_FROM_CAPTURE, self.hide_from_capture.isChecked())

        self._saves["Performance", "Screen Capture"] = save
        return on_screen

    def _logs_card(self) -> QWidget:
        """(0.8) Logs, on App › Your Data."""
        from sprigcast.app import logbook, share_reports

        self.share_streams = _switch(share_reports.enabled(), "After each stream, a crash, or an import that missed "
                                     "something: the log and your PC's details. Keys, passwords, names, addresses and "
                                     "chat are removed first. Kept 30 days")
        self.share_streams.setAccessibleName(tr(share_reports.LABEL))
        self.keep_logs = QComboBox()
        for days in logbook.KEEP_CHOICES:
            self.keep_logs.addItem(tr("{days} Days", days=days) if days else tr("Forever"), tr(days))
        self.keep_logs.setCurrentIndex(max(0, self.keep_logs.findData(logbook.keep_days())))
        copy = _pill("Copy")
        copy.setToolTip(share_reports.install_id())
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(share_reports.install_id()))
        install = QHBoxLayout()
        install.setSpacing(12)
        short = QLabel(share_reports.install_id()[:8] + "…")
        short.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        install.addWidget(short)
        install.addWidget(copy)
        install_row = SetRow("Install ID", install)
        logs = rows_card("Logs", SetRow("Share logs", self.share_streams), SetRow("Keep for", _snug(self.keep_logs)),
                         install_row)

        def save() -> None:
            settings = QSettings()
            settings.setValue(logbook.KEEP_SETTING, self.keep_logs.currentData())
            if self.share_streams.isChecked() != share_reports.enabled(settings):  # untouched: still asked after a stream
                share_reports.set_enabled(self.share_streams.isChecked(), settings)

        self._saves["App", "Logs"] = save
        return logs

    def _your_data_part(self) -> QWidget:
        """(0.8) App › Your Data. Settings File: this setup's choices in a file, and back. Bring your scenes: OBS, Streamlabs or Meld. Your data:
        Clear My Data (keys, sign-ins, settings and files go, then SprigCast closes)."""
        from sprigcast.app.settings_window import CardColumns

        def card(title: str, note: str, more: str, *buttons: QPushButton) -> QGroupBox:
            box = QGroupBox(tt(title))
            col = QVBoxLayout(box)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(12)
            col.addWidget(_note(note, more))
            row = QHBoxLayout()
            row.setSpacing(10)
            for button in buttons:
                row.addWidget(button)
            row.addStretch(1)
            col.addLayout(row)
            return box

        self.export_button = _pill("Save Settings to a File…")
        self.export_button.setToolTip(tr("Saves the settings you have applied. Changes not applied yet aren't in it."))
        self.export_button.clicked.connect(lambda: self.on_export_settings and self.on_export_settings(self))
        self.import_settings_button = _pill("Load Settings from a File…")
        self.import_settings_button.setToolTip(tr("Settings closes first. Changes you haven't applied are dropped."))
        self.import_settings_button.setEnabled(not (self.streaming or self.recording))
        self.import_settings_button.clicked.connect(lambda: self.on_import_settings and self.on_import_settings(self))
        self.import_button = _pill("Bring scenes over")
        self.import_button.setToolTip(tr("Settings closes first. Changes you haven't applied are dropped."))
        self.import_button.clicked.connect(lambda: self.on_import and self.on_import(self))
        self.clear_data_button = QPushButton(tt("Clear my data…"))
        self.clear_data_button.setStyleSheet(theme.REMOVE_PILL)
        self.clear_data_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_data_button.setAutoDefault(False)
        self.clear_data_button.setToolTip(tr("Delete everything SprigCast keeps on this PC."))
        self.clear_data_button.clicked.connect(lambda: self.on_clear_data and self.on_clear_data(self))
        page = CardColumns()
        # (Dew's settings review 12-23) it was called Backup, beside Clear My Data, but holds no gardens: said plainly
        page.add(card("Settings File", "Your choices only: encoders, recording, hotkeys and options. Your gardens, "
                      "blooms and sprigs aren't in it (save a garden from the Gardens picker's Export), and neither "
                      "are stream keys.", "", self.export_button, self.import_settings_button))
        page.add(card("From another app", "OBS, Streamlabs or Meld", "Bring your scenes over from OBS, Streamlabs or Meld.",
                      self.import_button))
        page.add(self._logs_card())  # (0.8) from General › Privacy
        page.add(card("Clear my data", "Removes keys, sign-ins, gardens and settings from this computer.",
                      "Everything SprigCast keeps on this computer: gardens, keys, sign-ins and settings.",
                      self.clear_data_button))
        return page

    # Look --------------------------------------------------------------------------

    def _look_page(self) -> QWidget:
        """The theme, text size and a color preset. Text size shows after a restart: every layout in the app is
        measured from it as SprigCast starts (theme.py)."""
        return self._short_tabs("Look", (("Theme", self._theme_part), ("Preview", self._look_preview_part)))

    def _theme_part(self) -> QWidget:
        from sprigcast.app.look_preview import ThemeTile
        from sprigcast.app.settings_window import CardColumns, THEME_TILES_ACROSS

        look = QGroupBox(tt("Theme"))
        box = QVBoxLayout(look)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(14)
        self.theme = QComboBox()  # what is picked; the tiles below are how you pick it
        for key, label in theme.THEMES.items():
            self.theme.addItem(tr(label), key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(theme.chosen_theme())))
        self.theme.hide()
        box.addWidget(self.theme)
        # Dark or Light: each has its own themes, and only that list shows (user 2026-11-28).
        self.theme_mode = Segmented(list(theme.MODES.items()), theme.mode_of(self.theme.currentData()))
        box.addWidget(self.theme_mode, 0, Qt.AlignmentFlag.AlignLeft)
        tiles = QGridLayout()
        tiles.setContentsMargins(0, 0, 0, 0)
        tiles.setSpacing(10)
        self.theme_tiles: dict[str, ThemeTile] = {}
        for key, label in theme.THEMES.items():
            tile = ThemeTile(key, label, theme.chosen_colors(), look)
            tile.setMaximumWidth(16777215)  # the row's tiles share its width
            tile.setChecked(key == self.theme.currentData())
            tile.clicked.connect(lambda _=False, k=key: self.theme.setCurrentIndex(self.theme.findData(k)))
            self.theme_tiles[key] = tile
        for column in range(THEME_TILES_ACROSS):
            tiles.setColumnStretch(column, 1)
        box.addLayout(tiles)
        last_in: dict[str, str] = {theme.mode_of(self.theme.currentData()): self.theme.currentData()}

        def show_mode(mode: str, pick: bool = True) -> None:
            shown = [key for key in self.theme_tiles if theme.mode_of(key) == mode]
            for tile in self.theme_tiles.values():
                tiles.removeWidget(tile)
                tile.hide()
            for i, key in enumerate(shown):
                tiles.addWidget(self.theme_tiles[key], i // THEME_TILES_ACROSS, i % THEME_TILES_ACROSS)
                self.theme_tiles[key].show()
            if pick and theme.mode_of(self.theme.currentData()) != mode:  # the theme last picked in this mode
                self.theme.setCurrentIndex(self.theme.findData(last_in.get(mode, shown[0])))

        show_mode(self.theme_mode.value() or "dark", pick=False)
        self.theme_mode.picked.connect(show_mode)

        def theme_picked() -> None:
            key = self.theme.currentData()
            last_in[theme.mode_of(key)] = key  # coming back to a mode brings back the theme last picked in it
            for name, tile in self.theme_tiles.items():
                tile.setChecked(name == key)
            self._show_look()

        self.theme.currentIndexChanged.connect(theme_picked)

        self.text_size = Segmented([(key, label) for key, (label, _scale) in theme.TEXT_SIZES.items()],
                                   theme.chosen_text_size())
        self.text_size.picked.connect(lambda _k: self._show_look())
        self.spacing = Segmented([(key, label) for key, (label, _scale) in theme.SPACINGS.items()],
                                 theme.chosen_spacing())
        self.spacing.setToolTip(tr("The room between and around things. Takes effect the next time SprigCast opens."))
        spacing_row = SetRow("Spacing", self.spacing)
        text = rows_card("Text", SetRow("Text size", self.text_size), spacing_row)
        self.color_preset = Segmented(list(theme.COLOR_PRESETS.items()), theme.chosen_colors())
        self.color_preset.picked.connect(lambda _k: self._show_look())
        self.color_preset.picked.connect(lambda preset: [t.show_preset(preset) for t in self.theme_tiles.values()])
        colors = rows_card("Colors", SetRow("Color Mode", self.color_preset))  # (Lichen b4) not "Colors" under "Colors"
        page = CardColumns()
        page.add(look, wide=True)
        page.add(text)
        page.add(colors)
        page.add(self._holiday_card())
        page.add(self._language_card())  # (0.8) from General › Startup
        self._saves["Look", "Theme"] = self._save_look
        return page

    def _holiday_card(self) -> QWidget:
        """(user 2026-12-27) the small effect in the top bar, and the streamer's birthday (fireworks that day)."""
        from sprigcast.app import holiday_effect

        self.holiday_on = _switch(holiday_effect.chosen() != holiday_effect.OFF)
        self.holiday_effect = QComboBox()
        for key, label in holiday_effect.CHOICES.items():
            self.holiday_effect.addItem(tr(label), key)
        picked = str(QSettings().value(holiday_effect.KEY, holiday_effect.AUTO) or holiday_effect.AUTO)
        self.holiday_effect.setCurrentIndex(max(0, self.holiday_effect.findData(picked)))
        _snug(self.holiday_effect)
        effect_row = SetRow("Effect", self.holiday_effect)
        effect_row.setVisible(self.holiday_on.isChecked())  # (Petal: nothing to pick while it's off)
        self.holiday_on.toggled.connect(effect_row.setVisible)
        born = holiday_effect.birthday()
        self.birth_month = QComboBox()
        self.birth_month.addItem(tr("None"), 0)
        for number, name in enumerate(MONTHS, 1):
            self.birth_month.addItem(tr(name + "||month"), number)  # ("May" alone is the short month name)
        self.birth_month.setCurrentIndex(born[0] if born else 0)
        _snug(self.birth_month)
        self.birth_day = QComboBox()
        for number in range(1, 32):
            self.birth_day.addItem(str(number), number)
        self.birth_day.setCurrentIndex(born[1] - 1 if born else 0)
        _snug(self.birth_day)

        def fit_days() -> None:  # only the days that month has (29 for February)
            month = self.birth_month.currentData() or 0
            days = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[month - 1] if month else 31
            for i in range(31):
                self.birth_day.view().setRowHidden(i, i >= days)
            if self.birth_day.currentIndex() >= days:
                self.birth_day.setCurrentIndex(days - 1)
            self.birth_day.setVisible(bool(month))
            rows.setFixedWidth(date.sizeHint().width())  # (the month keeps to the right edge on its own)

        rows = QWidget()
        date = QHBoxLayout(rows)
        date.setContentsMargins(0, 0, 0, 0)
        date.setSpacing(8)
        date.addWidget(self.birth_month)
        date.addWidget(self.birth_day)
        fit_days()  # (once the day box has its place: shown before that, it would be a window of its own)
        self.birth_month.currentIndexChanged.connect(lambda _i: fit_days())
        return rows_card("Holiday Effects", SetRow("Show Effects", self.holiday_on), effect_row,
                         SetRow("Your Birthday", rows,
                                tr("On this day SprigCast plays a little surprise when it opens. Never on stream.")))

    def _look_preview_part(self) -> QWidget:
        from sprigcast.app.look_preview import LookPreview
        from sprigcast.app.settings_window import CardColumns

        # What's picked on Theme, saved or not (Theme is this page's first tab, but a link can open this one)
        self.color_preview = LookPreview(self.theme.currentData(), self.color_preset.value() or theme.chosen_colors(),
                                         self.text_size.value() or theme.chosen_text_size())
        card = QGroupBox(tt("Preview"))
        QVBoxLayout(card).addWidget(self.color_preview)
        page = CardColumns()
        page.add(card, wide=True)
        return page

    def _show_look(self) -> None:
        """The Preview tab, once it's made, draws what's picked on Theme."""
        preview = self.__dict__.get("color_preview")
        if preview is not None:
            preview.show_theme(self.theme.currentData())
            preview.show_text_size(self.text_size.value() or "normal")
            preview.show_preset(self.color_preset.value() or "default")

    def _save_look(self) -> None:
        settings = QSettings()

        def looks() -> list[str]:  # as SprigCast reads them (a setting never saved counts as its default)
            return [theme.chosen_theme(), theme.chosen_text_size(), theme.chosen_spacing(), theme.chosen_colors()]

        before = looks()
        settings.setValue(theme.THEME_KEY, self.theme.currentData())
        settings.setValue(theme.TEXT_SIZE_KEY, self.text_size.value() or "normal")
        settings.setValue(theme.SPACING_KEY, self.spacing.value() or "normal")
        settings.setValue(theme.COLORS_KEY, self.color_preset.value() or "default")
        from sprigcast.app import holiday_effect

        effect_before = holiday_effect.chosen()
        settings.setValue(holiday_effect.KEY, self.holiday_effect.currentData() or holiday_effect.AUTO)
        settings.setValue(holiday_effect.ON_KEY, self.holiday_on.isChecked())
        month = self.birth_month.currentData() or 0
        born_before = holiday_effect.birthday()
        settings.setValue(holiday_effect.BIRTHDAY_KEY, f"{month:02d}-{self.birth_day.currentData():02d}" if month else "")
        if holiday_effect.birthday() != born_before:
            settings.remove(holiday_effect.SHOWN_KEY)  # (a new date: its surprise can play)
        after = looks()
        if holiday_effect.chosen() != effect_before or holiday_effect.birthday() != born_before \
                or after[0] != before[0]:  # (a new theme: the effect's colours for Dark or Light)
            holiday_effect.setting_changed()
        # (user 2026-12-04) a new theme or colors only: painted in place on Apply (restyle.py), live or not; text
        # size and spacing are measured into every layout, so those still reopen SprigCast
        self._looks_live = after != before and after[1:3] == before[1:3]
        self._looks_changed = after != before and not self._looks_live

    # Hotkeys -----------------------------------------------------------------------

    def _hotkeys_page(self) -> QWidget:
        from sprigcast.app.hotkeys_dialog import HotkeysPage

        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)
        self.hotkey_kinds = Segmented(list(HOTKEY_KINDS), "all")
        self.hotkey_kinds.setAccessibleName(tr("Show"))
        col.addWidget(self.hotkey_kinds, 0, Qt.AlignmentFlag.AlignLeft)
        self.hotkeys_page = HotkeysPage(self.collection, cards_later=self.isVisible())
        self.hotkey_kinds.picked.connect(self.hotkeys_page.show_kind)
        col.addWidget(self.hotkeys_page, 1)
        return holder

    # Connections -------------------------------------------------------------------

    def _connections_page(self, control) -> QWidget:
        def apps() -> QWidget:
            from sprigcast.app.settings_apps import AppCards

            self.app_cards = AppCards(control)
            self.app_cards.opened.connect(self._app_opened)
            return self.app_cards

        def remote() -> QWidget:
            from sprigcast.app.connections_page import ConnectionsPage

            self.connections_page = ConnectionsPage(control)
            self.connections_page.set_expert(self._expert)
            self._saves["Connections", "Remote Control"] = self.connections_page.apply
            return self.connections_page

        return self._short_tabs("Connections", (("Apps", apps), ("Remote Control", remote)))

    def _app_opened(self, key: str) -> None:
        """An app's card: TikFinity has a window of its own; the rest connect through Remote Control."""
        if key == "tikfinity" and self.on_tikfinity is not None:
            self.on_tikfinity(self)
        else:
            self.open_tab("Connections/Remote Control")

    # Updates -----------------------------------------------------------------------

    def _sound_cards(self) -> QWidget:
        from sprigcast.app.settings_apps import SoundCards

        cards = SoundCards()
        cards.opened.connect(self._open_sound)
        return cards

    def _updates_and_about(self) -> QWidget:
        """(0.8) App › Updates: the updates and, under them, About SprigCast (its version)."""
        from sprigcast.app.about import about_page

        page = self._updates_part()
        card = QGroupBox(tt("About SprigCast"))
        QVBoxLayout(card).addWidget(about_page())
        page.add(card, wide=True)
        return page

    def _updates_part(self) -> QWidget:
        from sprigcast import build_label, build_stamp, display_version
        from sprigcast.app.settings_window import CardColumns
        from sprigcast.app.updates import AUTO_CHECK, CHANNEL, CHANNEL_NAMES, auto_check_enabled, channel, channel_choice_shown
        from sprigcast.app.whats_new import whats_new
        from sprigcast.update import private_copy

        updates = QGroupBox(display_version())
        box = QVBoxLayout(updates)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(ROW_GAP)
        self.check_updates_button = _pill("Check now")
        self.check_updates_button.setEnabled(self.check_updates is not None)
        self.check_updates_button.clicked.connect(lambda: self.check_updates and self.check_updates())
        self.update_state = QLabel()
        self.update_state.setWordWrap(True)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 6)
        top.addWidget(self.update_state, 1)
        top.addWidget(self.check_updates_button)
        box.addLayout(top)
        updater = getattr(self.parent(), "updater", None)
        if updater is not None:  # (it hears each answer before this page does: updates._on_checked keeps it)
            updater.answered.connect(self._show_update_state)
            updater.looking.connect(self._show_update_looking)
        self._show_update_state()
        if updater is not None and updater._checking:  # the opening check is still on its way
            self._show_update_looking()
        self.auto_updates = _switch(auto_check_enabled(), "When SprigCast opens. Updates never install while you're live "
                                                          "or recording")
        box.addWidget(SetRow("Check automatically", self.auto_updates))
        self.update_channel = None
        if channel_choice_shown():
            self.update_channel = QComboBox()
            for text, value in CHANNEL_NAMES:
                self.update_channel.addItem(tt(text), value)
            self.update_channel.setCurrentIndex(max(0, self.update_channel.findData(channel())))
            box.addWidget(SetRow("Get", _snug(self.update_channel)))
        shown, stamp = build_label(), build_stamp()
        if stamp and private_copy(stamp):  # not the run's long id (Dew, V1 build 2 on the PC, 2026-12-04)
            commit = str(stamp.get("commit") or "").strip()
            name = str(stamp.get("name") or "").strip()  # Pollen's build_name, e.g. "V1 build 6" (#1184)
            shown = f"{display_version()} · " + (name or tt("Private build")) + (f" ({commit})" if commit else "")
        if shown != display_version():  # a test build: which one, for reports
            box.addWidget(_note(shown))
        self._add_go_back(box)
        page = CardColumns()
        page.add(updates)
        news = whats_new()
        if news:
            card = QGroupBox(tt("What's new"))
            col = QVBoxLayout(card)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(8)
            for line in news:
                label = QLabel(tt(line))
                label.setWordWrap(True)
                label.setStyleSheet("font-weight: 700; background: transparent;")
                col.addWidget(label)
            page.add(card)

        def save() -> None:
            settings = QSettings()
            settings.setValue(AUTO_CHECK, self.auto_updates.isChecked())
            if self.update_channel is not None:
                settings.setValue(CHANNEL, self.update_channel.currentData())

        self._saves["App", "Updates"] = save
        return page

    def _show_update_looking(self) -> None:
        """A check is under way: said here from the first press, not only in the main window's bottom line, which
        Settings covers (user 2026-12-28: "it took a few taps for it to finally give feedback")."""
        import shiboken6

        label = self.__dict__.get("update_state")
        if label is None or not shiboken6.isValid(label):
            return
        self.check_updates_button.setEnabled(False)
        label.setText(tr("Checking…"))
        label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; background: transparent;")

    def _show_update_state(self, error: str = "") -> None:
        """What the last check this run really found; not checked (or it failed) never reads as up to date."""
        import shiboken6

        from sprigcast.app import updates

        label = self.__dict__.get("update_state")
        if label is None or not shiboken6.isValid(label):
            return
        self.check_updates_button.setEnabled(self.check_updates is not None)
        found = None if error else updates.found_this_run()
        good = found == ""
        label.setText(f"● {tt('Up to date')}" if good else tr("{version} is out", version=found) if found
                      else tr("Couldn't check for updates") if error else tt("Not checked yet"))
        color = theme.ACCENT if good else theme.TEXT_BRIGHT if found else theme.LABEL
        label.setStyleSheet(f"color: {color}; font-weight: 800; background: transparent;")

    # Video → This PC -----------------------------------------------------------------

    def _this_pc_part(self) -> QWidget:
        """The tier Optimize picked, and the settings that decide how much of the PC SprigCast uses."""
        from sprigcast.app import lowend
        from sprigcast.app import settings_window as sw
        from sprigcast.core import graphics_card, motion

        self.tier = _TierLabel(tr("Checking…"))
        self.tier.setObjectName("valueChip")
        self.optimize_button = _pill("Optimize again", theme.APPLY_COLORS)  # (0.8 flat) sky blue: it runs a test
        self.optimize_button.setToolTip(tr("Check this PC and pick stream and recording settings that fit it"))
        self.optimize_button.setEnabled(not (self.streaming or self.recording))
        self.optimize_button.clicked.connect(self._optimize)
        tier_row = QHBoxLayout()
        tier_row.setSpacing(10)
        tier_row.addWidget(self.tier)
        tier_row.addWidget(self.optimize_button)
        rows = [SetRow("Settings for", tier_row)]
        stored = lowend.stored_tier()
        if stored:
            self.tier.setText(tr(lowend.TIERS[stored]))
        else:  # never optimized: worked out from the PC on a worker (reading the registry can take a moment)
            self._ask_tier()

        self.priority = QComboBox()
        for key, label in priority.LEVELS.items():
            self.priority.addItem(tr(label), key)
        self.priority.setCurrentIndex(max(0, self.priority.findData(priority.chosen())))
        self.priority.setToolTip(tr("Above normal keeps the stream smooth while a game uses the CPU"))
        self.priority_row = SetRow("Priority", _snug(self.priority))
        rows.append(self.priority_row)
        if not systems.has("process_priority"):  # a Mac or Linux won't raise an app's priority without admin rights
            self.priority_row.hide()
        self.graphics_card = None
        gpus = graphics_card.cards()
        if graphics_card.offered(gpus):  # two or more cards, on Windows or Linux (core/graphics_card.py)
            self.graphics_card = QComboBox()
            self.graphics_card.addItem(tr("Automatic"), graphics_card.AUTOMATIC)
            for gpu in sorted(gpus, key=lambda c: c.name.lower()):
                self.graphics_card.addItem(gpu.name, gpu.key)
            self.graphics_card.setCurrentIndex(max(0, self.graphics_card.findData(graphics_card.chosen())))
            self.graphics_card.setToolTip(tr("Automatic uses the fastest card.\nA new choice is used after a restart."))
            self.graphics_card.currentIndexChanged.connect(lambda _i: self._show_restart_note())
            rows.append(SetRow("Graphics card", _snug(self.graphics_card)))
        self.sleep_sources = QComboBox()
        for key, label in sw.SLEEP_CHOICES.items():
            self.sleep_sources.addItem(tt(label), key)
        self.sleep_sources.setCurrentIndex(max(0, self.sleep_sources.findData(sw.sleep_policy())))
        self.sleep_sources.setToolTip(tr("Paused sources use no memory or CPU and start again when their bloom is "
                                         "shown.\nA paused camera takes about a second to come back, unless it's set to "
                                         "stay ready."))
        hidden = SetRow("Hidden sprigs", _snug(self.sleep_sources))  # (0.8) the app's word
        hidden.label.setWordWrap(False)  # (Lichen b4) two short words: whole on one line, not wrapped
        rows.append(hidden)

        now = sw.preview_choice()
        # Preview while live: on or off, then how smooth (user 2026-11-27)
        self.preview_live_on = _switch(now != "off", "Off: the previews stop drawing while you're live or recording, "
                                       "leaving more\nof the graphics card for the stream. Your stream looks the same.")
        self.preview_live = sw._Picks(list(sw.PREVIEW_PICKS.items()), now if now != "off" else "smooth")
        self.preview_live.setToolTip(tr("Light draws the preview half as often: lighter on a slower PC."))
        self.preview_speed_row = SetRow("Preview speed", self.preview_live)
        self.preview_live_on.toggled.connect(self.preview_speed_row.setVisible)
        self.plugin_motion = sw._Picks([(k, tr(v)) for k, v in motion.PICKS.items()], motion.chosen())
        self.plugin_motion.setToolTip(tr("Light: plugins that move (Emote wall, Ticker, Critter Catch, Now playing, "
                                         "Audio visualizer)\ndraw fewer pictures a second. Lighter on a slower PC."))
        page = sw.CardColumns()
        page.add(rows_card("This Mac" if sys.platform == "darwin" else "This PC", *rows))
        page.add(rows_card("While you're live", SetRow("Preview while live", self.preview_live_on),
                           self.preview_speed_row, SetRow("Plugin motion", self.plugin_motion)))
        page.add(self._capture_card())  # (0.8) from General › Privacy
        numbers = getattr(self.parent(), "stats_strip", None)
        if numbers is not None:  # (0.8) where to see what this computer is doing, now
            see = _pill("Open")
            see.clicked.connect(lambda: numbers.is_open() or numbers.toggle())
            card = rows_card("All the Numbers", SetRow("CPU, memory, frames and each place", see))
            card.layout().addWidget(_note("Also opens with Ctrl+Shift+S."))
            page.add(card)
        if now == "off":
            self.preview_speed_row.hide()

        def save() -> None:
            settings = QSettings()
            settings.setValue(sw.SLEEP_SETTING, self.sleep_sources.currentData())
            settings.setValue(sw.PREVIEW_LIVE,
                              self.preview_live.currentData() if self.preview_live_on.isChecked() else "off")
            motion.save(self.plugin_motion.currentData())
            if self.graphics_card is not None and self.graphics_card.currentData() != graphics_card.chosen():
                graphics_card.choose(self.graphics_card.currentData(), settings)
                log.info("graphics card: %s chosen, used from the next start", self.graphics_card.currentText())
            level = self.priority.currentData()
            if level != priority.chosen():
                priority.remember(level, settings)
                priority.set_cpu_priority(level)

        self._saves["Performance", "This Computer"] = save
        return page

    def _ask_tier(self) -> None:
        from sprigcast.app import lowend
        from sprigcast.core import workers

        found: list[str] = []
        workers.run(lambda: found.append(lowend.tier(lowend.pc_facts())), name="pc-tier")

        def show() -> None:
            if found:
                self._tier_poll.stop()
                stored_now = lowend.stored_tier()  # Optimize may have run meanwhile (row 178)
                self.tier.setText(tr(lowend.TIERS[stored_now] if stored_now else lowend.TIERS[found[0]]))
                self.tier.setToolTip("" if stored_now else tr("Not optimized yet: Optimize again checks this PC "
                                                              "and picks settings that fit it"))

        self._tier_poll = QTimer(self, interval=100)
        self._tier_poll.timeout.connect(show)
        self._tier_poll.start()
