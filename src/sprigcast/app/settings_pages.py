"""The Settings pages that are plain cards of rows (0.7): My Setup, General, Look, Hotkeys, Connections, Updates and
Video's This PC. Each is short tabs, and a tab is made when it's first opened. A tab that was made saves itself
(_saves); one never opened still matches what's saved, so it's left alone.

Mixed into settings_window.SettingsWindow, which has the rail, the search and the Save, Apply and Close row."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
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
from sprigcast.app.settings_cards import SetCard, line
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
        from sprigcast.app.settings_cards import PageCards

        starts, closes = self._startup_cards()
        file, other, data = self._data_cards()
        return PageCards([starts, closes, self._about_card()], [self._updates_card(), other, data],
                         [file, self._logs_card()])

    def _building_page(self) -> QWidget:
        """Building: snapping, what shows on the canvas, projectors (was General › Editing)."""
        return self._editing_part()

    def _performance_page(self) -> QWidget:
        """Performance: this computer, while you're live, screen capture and All the Numbers (was Video › This PC)."""
        return self._this_pc_part()

    def _startup_cards(self) -> tuple[SetCard, SetCard]:
        from PySide6.QtWidgets import QSystemTrayIcon

        from sprigcast.app import tray

        q = QSettings()
        on_windows, mac = sys.platform == "win32", sys.platform == "darwin"
        self.start_with_windows = _switch(
            autostart.enabled(), "When Windows starts it, SprigCast always opens minimized to the taskbar" if on_windows
            else "Started this way, SprigCast opens minimized")
        self.start_with_windows.setEnabled(autostart.supported())
        self.start_minimized = _switch(q.value(autostart.START_MINIMIZED, False, type=bool))
        start_row = line("Open SprigCast", self.start_with_windows)
        starts = SetCard("power", "When your PC starts").add(start_row, line("Start minimized", self.start_minimized))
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
        closes = SetCard("window", "When you close it").add(
            line("Keep running in the menu bar" if mac else "Keep running in the tray", self.tray_close),
            line("Show in the menu bar" if mac else "Show in the tray", self.tray_show),
            line("Minimize to the menu bar" if mac else "Minimize to the tray", self.tray_minimize))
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
            closes.set_say(tr("No Tray on This Desktop"))
            closes.setToolTip(tr("This desktop has no tray. On GNOME, turn on the AppIndicator extension, "
                                 "then open Settings again."))
        self._saves["App", "Startup"] = self._save_startup
        return starts, closes

    def _save_startup(self) -> None:
        from sprigcast.app import tray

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

    def _start_and_stop(self) -> tuple[SetCard, SetCard, SetCard]:
        """Ask Me First, Also Start (going live and recording together, user 2026-12-02) and the stream's delay."""
        from sprigcast.app import settings_window as sw
        from sprigcast.app.going_live_cards import DelayCard

        q = QSettings()
        self.confirm_go_live = _switch(q.value(sw.CONFIRM_GO_LIVE, False, type=bool))
        self.confirm_stream = _switch(sw.confirm_enabled(sw.CONFIRM_STREAM))
        self.confirm_recording = _switch(sw.confirm_enabled(sw.CONFIRM_RECORDING))
        ask = SetCard("outline:shield", "Ask me first").add(line("Before going live", self.confirm_go_live),
                                                    line("Before ending the stream", self.confirm_stream),
                                                    line("Before stopping a recording", self.confirm_recording))
        self.record_with_live = _switch(self._records_with_live(),
                                        "Recording starts with the stream and stops when it ends.")
        self.record_with_live.toggled.connect(self._same_with_live)
        # (Dew's settings review 12-23) "Instant replay" here and "Clips" on the Recording page were one thing: one name
        self.replay_on_live = _switch(q.value(sw.REPLAY_ON_LIVE, False, type=bool),
                                      "Keeps your last seconds ready, so Save Replay makes a clip (Recording › Clips)")
        self.keep_recording = _switch(q.value(sw.KEEP_RECORDING, False, type=bool),
                                      "With Recording on: it carries on when the stream ends")
        also = SetCard("record", "Also start", tr("When you go live")).add(
            line("Recording", self.record_with_live), line("Clips", self.replay_on_live),
            line("Keep recording after the stream", self.keep_recording))
        # (Settings 0.8, user OK 12-23) the stream delay is about when viewers see it: here, not with the picture
        delay = DelayCard(self.streaming)
        self.delay_on, self.stream_delay = delay.switch, delay.seconds

        def save() -> None:
            from sprigcast.app import output_page

            settings = QSettings()
            if not self.streaming:
                settings.setValue(output_page.STREAM_DELAY, delay.value())
            self.collection.recording.record_when_live = self.record_with_live.isChecked()
            for key, tick in ((sw.CONFIRM_STREAM, self.confirm_stream), (sw.CONFIRM_RECORDING, self.confirm_recording),
                              (sw.CONFIRM_GO_LIVE, self.confirm_go_live), (sw.KEEP_RECORDING, self.keep_recording),
                              (sw.REPLAY_ON_LIVE, self.replay_on_live)):
                settings.setValue(key, tick.isChecked())

        self._saves["Going Live", "Start and Stop"] = save
        return ask, also, delay

    def _records_with_live(self) -> bool:
        """Record When I Go Live as it is now, saved or not: one switch on two pages, Going Live and Recording."""
        for switch in (self.__dict__.get("record_with_live"),
                       getattr(self.__dict__.get("recording_cards"), "record_with_live", None)):
            if switch is not None:
                return switch.isChecked()
        return self.collection.recording.record_when_live

    def _same_with_live(self, on: bool) -> None:
        for switch in (self.__dict__.get("record_with_live"),
                       getattr(self.__dict__.get("recording_cards"), "record_with_live", None)):
            if switch is not None and switch.isChecked() != on:
                switch.setChecked(on)

    def _editing_part(self) -> QWidget:
        from sprigcast.app import projector
        from sprigcast.app.settings_cards import PageCards, held, number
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
        self.snap_distance = number(round(now["distance"]), 1, 200, "Distance")  # (Petal) typed
        self.snap_distance.setToolTip(tr("How close a part comes before it snaps"))
        self.snap_to = {key: _switch(now[key]) for key in ("edges", "sources", "center")}
        snapping = SetCard("thirds", "Snapping").add(
            line("Snap", self.snap_on), line("Distance", held(self.snap_distance, "px")),
            line("To the Canvas Edges", self.snap_to["edges"]), line("To Other Sprigs", self.snap_to["sources"]),
            line("To the Center", self.snap_to["center"]))

        def follow(on: bool) -> None:
            for box in (self.snap_distance, *self.snap_to.values()):
                box.setEnabled(on)

        self.snap_on.toggled.connect(follow)
        follow(self.snap_on.isChecked())

        self.projector_on_top = _switch(projector.on_top(), "Projector windows stay above other windows")
        self.projector_hide_pointer = _switch(projector.hide_pointer(), "On full-screen projectors")
        self.projector_reopen = _switch(projector.reopen(), "The projectors open when you close SprigCast come back "
                                                            "when it starts")
        popouts = SetCard("out", "Projectors").add(line("Always on top", self.projector_on_top),
                                                   line("Hide the mouse pointer", self.projector_hide_pointer),
                                                   line("Reopen next time", self.projector_reopen))
        self.show_overflow = _switch(show_overflow_setting(),
                                     "In Build, the parts of things hanging off the canvas are drawn hatched")
        self.show_samples = _switch(show_samples_setting(),
                                    "In an open sprig, plugins with nothing to show yet are drawn as a faded sample. "
                                    "Off: they show only when they pop up, or while picked.")
        drawn = SetCard("monitor", "On the Canvas").add(line("Show Outside the Canvas", self.show_overflow),
                                                        line("Plugin samples", self.show_samples))
        self.keep_original_size = _switch(keep_original_size_setting(),
                                          "Off: new cameras, captures and screens come in as big as fits the canvas. "
                                          "On: they come in at the size they're read, and only shrink to fit.")
        new_ones = SetCard("sprig", "New Sprigs").add(line("Keep Original Size", self.keep_original_size))

        def save() -> None:
            settings = QSettings()
            settings.setValue("editing/snap", self.snap_on.isChecked())
            settings.setValue("editing/snap_distance", float(self.snap_distance.value()))
            for key, tick in self.snap_to.items():
                settings.setValue(f"editing/snap_{key}", tick.isChecked())
            settings.setValue(OVERFLOW_KEY, self.show_overflow.isChecked())
            settings.setValue(KEEP_SIZE_KEY, self.keep_original_size.isChecked())
            set_show_samples(self.show_samples.isChecked())
            settings.setValue(projector.HIDE_POINTER, self.projector_hide_pointer.isChecked())
            settings.setValue(projector.ON_TOP, self.projector_on_top.isChecked())
            settings.setValue(projector.REOPEN, self.projector_reopen.isChecked())

        self._saves["Building", "Building"] = save
        return PageCards([snapping], [drawn, new_ones], [popouts])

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
        language = SetCard("globe", "Language").add(line("Language", self.language))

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
        on_screen = SetCard("snap", "Screen capture").add(line("Hide SprigCast from capture", self.hide_from_capture))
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
        from sprigcast.app.settings_cards import held

        logs = SetCard("bug", "Logs").add(line("Share logs", self.share_streams),
                                          line("Keep for", _snug(self.keep_logs)),
                                          line("Install ID", held(share_reports.install_id()[:8] + "…", copy, gap=12)))

        def save() -> None:
            settings = QSettings()
            settings.setValue(logbook.KEEP_SETTING, self.keep_logs.currentData())
            if self.share_streams.isChecked() != share_reports.enabled(settings):  # untouched: still asked after a stream
                share_reports.set_enabled(self.share_streams.isChecked(), settings)

        self._saves["App", "Logs"] = save
        return logs

    def _data_cards(self) -> tuple[SetCard, SetCard, SetCard]:
        """Settings File: this setup's choices in a file, and back. From Another App: OBS, Streamlabs or Meld. Your
        Data: Clear (keys, sign-ins, settings and files go, then SprigCast closes)."""
        self.export_button = _pill("Save||settings file")
        self.export_button.setAccessibleName(tt("Save Settings to a File…"))
        self.export_button.setToolTip(tr("Saves the settings you have applied. Changes not applied yet aren't in it."))
        self.export_button.clicked.connect(lambda: self.on_export_settings and self.on_export_settings(self))
        self.import_settings_button = _pill("Load||settings file")
        self.import_settings_button.setToolTip(tr("Settings closes first. Changes you haven't applied are dropped."))
        self.import_settings_button.setEnabled(not (self.streaming or self.recording))
        self.import_settings_button.clicked.connect(lambda: self.on_import_settings and self.on_import_settings(self))
        self.import_button = _pill("Bring Over", theme.SAVE_COLORS)
        self.import_button.setToolTip(tr("Settings closes first. Changes you haven't applied are dropped."))
        self.import_button.clicked.connect(lambda: self.on_import and self.on_import(self))
        self.clear_data_button = QPushButton(tt("Clear||my data"))
        self.clear_data_button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.REMOVE_COLORS)
        self.clear_data_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_data_button.setAutoDefault(False)
        self.clear_data_button.setToolTip(tr("Delete everything SprigCast keeps on this PC."))
        self.clear_data_button.clicked.connect(lambda: self.on_clear_data and self.on_clear_data(self))
        # (Dew's settings review 12-23) it holds no gardens: said on its own line
        file = SetCard("folder", "Settings File", tr("No gardens or stream keys in it")).add(
            line("Save to a File", self.export_button), line("Load From a File", self.import_settings_button))
        file.head.setToolTip(tr("Your choices only: encoders, recording, hotkeys and options. Your gardens, blooms and "
                                "sprigs aren't in it (save a garden from the Gardens picker's Export), and neither are "
                                "stream keys."))
        other = SetCard("in", "From another app").add(line("OBS, Streamlabs or Meld", self.import_button))
        data = SetCard("lock", "Your Data", tr("On this computer only")).add(
            line("Keys, Sign-Ins, Gardens, Settings", self.clear_data_button))
        return file, other, data

    # Look --------------------------------------------------------------------------

    def _look_page(self) -> QWidget:
        """The theme, text size and a color preset. Text size shows after a restart: every layout in the app is
        measured from it as SprigCast starts (theme.py)."""
        from sprigcast.app.look_preview import LookPreview, ThemeTile
        from sprigcast.app.settings_cards import Block, PageCards, Radios
        from sprigcast.app.settings_window import THEME_TILES_ACROSS

        look = SetCard("palette", "Theme")
        self.theme = QComboBox()  # what is picked; the tiles below are how you pick it
        for key, label in theme.THEMES.items():
            self.theme.addItem(tr(label), key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(theme.chosen_theme())))
        self.theme.setParent(look)
        self.theme.hide()
        # Dark or Light: each has its own themes, and only that list shows (user 2026-11-28).
        self.theme_mode = Segmented(list(theme.MODES.items()), theme.mode_of(self.theme.currentData()))
        holder = QWidget()
        tiles = QGridLayout(holder)
        tiles.setContentsMargins(0, 0, 0, 0)
        tiles.setSpacing(10)
        self.theme_tiles: dict[str, ThemeTile] = {}
        for key, label in theme.THEMES.items():
            tile = ThemeTile(key, label, theme.chosen_colors(), holder)
            tile.setMaximumWidth(16777215)  # the row's tiles share its width
            tile.setChecked(key == self.theme.currentData())
            tile.clicked.connect(lambda _=False, k=key: self.theme.setCurrentIndex(self.theme.findData(k)))
            self.theme_tiles[key] = tile
        for column in range(THEME_TILES_ACROSS):
            tiles.setColumnStretch(column, 1)
        look.add(line("Mode", self.theme_mode), Block(holder))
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
            look.set_say(self.theme.currentText())
            self._show_look()

        self.theme.currentIndexChanged.connect(theme_picked)
        look.set_say(self.theme.currentText())

        self.text_size = Segmented([(key, label) for key, (label, _scale) in theme.TEXT_SIZES.items()],
                                   theme.chosen_text_size())
        self.text_size.picked.connect(lambda _k: self._show_look())
        self.spacing = Segmented([(key, label) for key, (label, _scale) in theme.SPACINGS.items()],
                                 theme.chosen_spacing())
        self.spacing.setToolTip(tr("The room between and around things. Takes effect the next time SprigCast opens."))
        self.spacing.picked.connect(lambda _k: self._show_look())
        size = SetCard("type", "Size").add(line("Text", self.text_size), line("Spacing", self.spacing))
        self.color_preset = Radios(list(theme.COLOR_PRESETS.items()), theme.chosen_colors(), look)
        self.color_preset.picked.connect(lambda _k: self._show_look())
        self.color_preset.picked.connect(lambda preset: [t.show_preset(preset) for t in self.theme_tiles.values()])
        colors = SetCard("drop", "Colors").add(*self.color_preset.rows)
        self.color_preview = LookPreview(self.theme.currentData(), theme.chosen_colors(), theme.chosen_text_size(),
                                         theme.chosen_spacing())
        preview = SetCard("eye", "Preview").add(Block(self.color_preview))
        self._saves["Look", "Theme"] = self._save_look
        return PageCards([look], [size, colors, self._language_card()], [self._holiday_card(), preview])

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
        effect_row = line("Effect", self.holiday_effect)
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
        born_row = line("Your Birthday", rows,
                        tip="On this day SprigCast plays a little surprise when it opens. Never on stream.")
        return SetCard("star", "Holiday Effects", tr("In the top bar, never on stream")).add(
            line("Show Effects", self.holiday_on), effect_row, born_row)

    def _show_look(self) -> None:
        """The Preview card draws what's picked: theme, colors, text size and spacing."""
        preview = self.__dict__.get("color_preview")
        if preview is not None:
            preview.show_theme(self.theme.currentData())
            preview.show_text_size(self.text_size.value() or "normal")
            preview.show_spacing(self.spacing.value() or "normal")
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

    def _sound_page(self) -> QWidget:
        from sprigcast.app.sound_cards import SoundPage

        def main(name: str, otherwise=None):  # (read when wanted: the window over the main one changes)
            return getattr(self.parent(), name, otherwise)

        page = self.sound_page = SoundPage(self.collection, self.recording, lambda: main("_last_levels", (0.0, {})),
                                           lambda: getattr(main("engine"), "mixer", None))
        page.wanted.connect(self._open_sound)
        page.loud.keep.clicked.connect(self._keep_meter_open)
        page.loud.keep.setEnabled(self.parent() is not None)
        page.tracks_changed.connect(self._tracks_from_sound)
        cards = self.__dict__.get("recording_cards")
        if cards is not None:
            page.show_tracks(cards.record_tracks.value())
        self._saves["Sound", "Sound"] = page.apply
        return page

    def _keep_meter_open(self) -> None:
        from sprigcast.app.loudness_window import keep_open

        keep_open(self.parent())

    def _tracks_from_sound(self, kept: list) -> None:
        """Sound's Tracks and What Gets Recorded's Sound Tracks are one setting."""
        cards = self.__dict__.get("recording_cards")
        if cards is not None:
            cards.record_tracks.set_value(kept)
            cards.saved_to.say_left()

    def _tracks_from_recording(self, kept: list) -> None:
        page = self.__dict__.get("sound_page")
        if page is not None:
            page.show_tracks(kept)

    def _about_card(self) -> SetCard:
        from sprigcast import build_label, build_stamp, display_version
        from sprigcast.app.about import licenses_url
        from sprigcast.app.settings_cards import held
        from sprigcast.app.support import SITE_URL, TIP_URL
        from sprigcast.update import private_copy

        card = SetCard("info", "About SprigCast", display_version() + " · " + tr("Open source, GPL 3.0"))
        card.head.setToolTip(tr("Open source under the GPL 3.0 or later."))
        links = []
        for name, url in (("Website", SITE_URL), ("Licenses", licenses_url()), ("Support", TIP_URL)):
            button = _pill(name)
            button.setToolTip(url)
            button.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            links.append(button)
        card.add(line("Links", held(*links)))
        shown, stamp = build_label(), build_stamp()
        if stamp and private_copy(stamp):  # not the run's long id (Dew, V1 build 2 on the PC, 2026-12-04)
            commit = str(stamp.get("commit") or "").strip()
            name = str(stamp.get("name") or "").strip()  # Pollen's build_name, e.g. "V1 build 6" (#1184)
            shown = f"{display_version()} · " + (name or tt("Private build")) + (f" ({commit})" if commit else "")
        if shown != display_version():  # a test build: which one, for reports
            card.add(line("Build", say=shown.removeprefix(display_version()).strip(" ·")))
        if sys.platform == "win32":
            card.add(line("ASIO", say="Steinberg Media Technologies GmbH", tip=""))
            card.rows[-1].setToolTip(tr("ASIO is a trademark of Steinberg Media Technologies GmbH."))
        return card

    def _updates_card(self) -> SetCard:
        from sprigcast import display_version
        from sprigcast.app.updates import AUTO_CHECK, CHANNEL, CHANNEL_NAMES, auto_check_enabled, channel, channel_choice_shown
        from sprigcast.app.whats_new import whats_new

        self.check_updates_button = _pill("Check now")
        self.check_updates_button.setEnabled(self.check_updates is not None)
        self.check_updates_button.clicked.connect(lambda: self.check_updates and self.check_updates())
        self.update_state = QLabel()
        self.update_state.setObjectName("picSay")
        card = SetCard("refresh", "Updates", display_version(), self.check_updates_button)
        card.fact_label(self.update_state)
        updater = getattr(self.parent(), "updater", None)
        if updater is not None:  # (it hears each answer before this page does: updates._on_checked keeps it)
            updater.answered.connect(self._show_update_state)
            updater.looking.connect(self._show_update_looking)
        self._show_update_state()
        if updater is not None and updater._checking:  # the opening check is still on its way
            self._show_update_looking()
        self.auto_updates = _switch(auto_check_enabled(), "When SprigCast opens. Updates never install while you're live "
                                                          "or recording")
        card.add(line("Check automatically", self.auto_updates))
        self.update_channel = None
        if channel_choice_shown():
            self.update_channel = QComboBox()
            for text, value in CHANNEL_NAMES:
                self.update_channel.addItem(tt(text), value)
            self.update_channel.setCurrentIndex(max(0, self.update_channel.findData(channel())))
            card.add(line("Get", _snug(self.update_channel)))
        if whats_new():
            self.whats_new_button = _pill("Read||news")
            self.whats_new_button.clicked.connect(self._read_whats_new)
            card.add(line("What's new", self.whats_new_button))
        card.add(*self._go_back_rows())

        def save() -> None:
            settings = QSettings()
            settings.setValue(AUTO_CHECK, self.auto_updates.isChecked())
            if self.update_channel is not None:
                settings.setValue(CHANNEL, self.update_channel.currentData())

        self._saves["App", "Updates"] = save
        return card

    def _read_whats_new(self) -> None:
        from sprigcast import display_version
        from sprigcast.app.card import CardDialog
        from sprigcast.app.modal import modal
        from sprigcast.app.whats_new import whats_new

        dialog = CardDialog("What's new", self, width=460)
        dialog.add_close()
        for words in (display_version(), *(tt(w) for w in whats_new())):
            label = QLabel(words)
            label.setWordWrap(True)
            quiet = words == display_version()
            label.setStyleSheet(f"color: {theme.LABEL if quiet else theme.TEXT_BRIGHT}; font-weight: 700;"
                                " background: transparent;")
            dialog.body.addWidget(label)
        dialog.done_button = dialog.add_buttons("Done", None)
        modal(dialog)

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
        from sprigcast.app.settings_cards import PageCards
        from sprigcast.core import graphics_card, motion

        self.tier = _TierLabel(tr("Checking…"))
        self.tier.setObjectName("picSay")
        self.optimize_button = _pill("Optimize", theme.APPLY_COLORS)  # (0.8 flat) sky blue: it runs a test
        self.optimize_button.setToolTip(tr("Check this PC and pick stream and recording settings that fit it"))
        self.optimize_button.setEnabled(not (self.streaming or self.recording))
        self.optimize_button.clicked.connect(self._optimize)
        pc = SetCard("monitor", "This Mac" if sys.platform == "darwin" else "This PC", tr("Set to"), self.optimize_button)
        pc.fact_label(self.tier, gap=4)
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
        self.priority_row = line("Priority", _snug(self.priority))
        pc.add(self.priority_row)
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
            pc.add(line("Graphics card", _snug(self.graphics_card)))
        self.sleep_sources = QComboBox()
        for key, label in sw.SLEEP_CHOICES.items():
            self.sleep_sources.addItem(tt(label), key)
        self.sleep_sources.setCurrentIndex(max(0, self.sleep_sources.findData(sw.sleep_policy())))
        self.sleep_sources.setToolTip(tr("Paused sources use no memory or CPU and start again when their bloom is "
                                         "shown.\nA paused camera takes about a second to come back, unless it's set to "
                                         "stay ready."))
        pc.add(line("Hidden sprigs", _snug(self.sleep_sources)))  # (0.8) the app's word

        now = sw.preview_choice()
        # Preview while live: on or off, then how smooth (user 2026-11-27)
        self.preview_live_on = _switch(now != "off", "Off: the previews stop drawing while you're live or recording, "
                                       "leaving more\nof the graphics card for the stream. Your stream looks the same.")
        self.preview_live = sw._Picks(list(sw.PREVIEW_PICKS.items()), now if now != "off" else "smooth")
        self.preview_live.setToolTip(tr("Light draws the preview half as often: lighter on a slower PC."))
        self.preview_speed_row = line("Preview speed", self.preview_live)
        self.preview_live_on.toggled.connect(self.preview_speed_row.setVisible)
        self.plugin_motion = sw._Picks([(k, tr(v)) for k, v in motion.PICKS.items()], motion.chosen())
        self.plugin_motion.setToolTip(tr("Light: plugins that move (Emote wall, Ticker, Critter Catch, Now playing, "
                                         "Audio visualizer)\ndraw fewer pictures a second. Lighter on a slower PC."))
        live = SetCard("live", "While you're live").add(
            line("Preview", self.preview_live_on), self.preview_speed_row, line("Plugin motion", self.plugin_motion))
        last = [self._capture_card()]  # (0.8) from General › Privacy
        numbers = getattr(self.parent(), "stats_strip", None)
        if numbers is not None:  # (0.8) where to see what this computer is doing, now
            see = _pill("Open")
            see.clicked.connect(lambda: numbers.is_open() or numbers.toggle())
            last.append(SetCard("bars", "All the Numbers", tr("CPU, memory, dropped frames")).add(
                line("Ctrl + Shift + S", see)))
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
        return PageCards([pc], [live], last)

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
