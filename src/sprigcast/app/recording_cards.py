"""Settings › Recording: one page of cards. What gets recorded, its files and picture (RecordingPage, recording_dialog.py),
where it's saved, clips, and with Expert on every row of the encoder and the file names."""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import snug_combo
from sprigcast.app.live_stage import Switch
from sprigcast.app.output_page import (
    CLIP_SECONDS,
    FILENAME,
    REPLAY_PREFIX,
    EncoderForm,
    apply_naming,
    stream_settings_words,
)
from sprigcast.app.recording_dialog import RecordingPage
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_cards import Block, PageCards, SetCard, held, line, number
from sprigcast.app.track_picker import TrackPicker
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

# Split Files: (label, minutes, GB)
SPLITS = (("Never", 0, 0.0), ("Every 30 min", 30, 0.0), ("Every hour", 60, 0.0), ("Every 2 hours", 120, 0.0),
          ("Every 4 hours", 240, 0.0), ("At 4 GB", 0, 3.9))
KEEPS = (0, 10, 25, 50, 100, 250, 500, 1000)  # Keep Screenshots and Keep Clips: 0 keeps them all
PAUSES = ((5, "After 5 minutes"), (15, "After 15 minutes"), (30, "After 30 minutes"), (0, "Never"))


def _pill(words: str) -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(theme.SMALL_PILL_STYLE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def _keep_box(value: int) -> QComboBox:
    box = QComboBox()
    for n in sorted({*KEEPS, max(0, value)}):  # (a number of their own, set before this was a list, stays)
        box.addItem(tr("Last {n}", n=n) if n else tt("Keep all"), n)
    box.setCurrentIndex(box.findData(max(0, value)))
    snug_combo(box)
    return box


class SavedTo(SetCard):
    """The recordings folder: what its drive has left (as hours of recording), and how many screenshots and clips to
    keep. The drive and the folder are read off the UI thread; what can't be known isn't shown."""

    def __init__(self, collection: SceneCollection, folder: QLineEdit, kbps):
        """folder: the RecordingPage's folder. kbps(): what a recording writes now (None: at a quality)."""
        self.change = _pill("Change")
        super().__init__("folder", "Saved to", action=self.change)
        self.folder_edit, self.kbps = folder, kbps
        self.change.clicked.connect(self._pick)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(9)
        words = QHBoxLayout()
        self.free, self.left = QLabel(), QLabel()
        self.free.setObjectName("cardRowName")
        self.left.setObjectName("cardRowSay")
        words.addWidget(self.free, 1)
        words.addWidget(self.left)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(7)
        self.bar.setAccessibleName(tr("Drive space used"))
        col.addLayout(words)
        col.addWidget(self.bar)
        self.drive_row = Block(inner, 14, 16)
        rec = collection.recording
        tip = ("Screenshots and clips go in a folder for each day. With a limit, the oldest "
               "are deleted as new ones arrive.\nRecordings are never deleted.")
        self.keep_screenshots, self.keep_clips = _keep_box(rec.keep_screenshots), _keep_box(rec.keep_clips)
        self.add(self.drive_row, line("Keep screenshots", self.keep_screenshots, tip=tip),
                 line("Keep clips", self.keep_clips, tip=tip))
        self.drive_row.hide()  # until its drive answers
        self._space: tuple[int, int] | None = None
        self._used: int | None = None
        self._asked = self._counting = None
        self._counted = False
        self._poll = QTimer(self, interval=80)
        self._poll.timeout.connect(self._answered)
        self.folder_edit.textChanged.connect(lambda _t: self.look())
        self.look()

    def _pick(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Recording folder"), self.folder_edit.text())
        if path:
            self.folder_edit.setText(path)

    def look(self) -> None:
        """The folder changed: its drive, as soon as it answers."""
        import shutil
        from pathlib import Path

        from sprigcast.app.settings_home import crumb
        from sprigcast.core import workers

        text = self.folder_edit.text().strip()
        self._space = self._used = None
        self.set_say(crumb(Path(text)) if text else "")
        self.head.setToolTip(text)
        self.say_left()
        if not text:
            return

        def read() -> tuple[int, int] | None:
            path = Path(text)
            while not path.exists() and path.parent != path:
                path = path.parent
            try:
                usage = shutil.disk_usage(path)
            except OSError:
                return None
            return usage.free, usage.total

        self._asked = workers.run(read, name="drive-space")
        self._poll.start()
        if self._counted:
            self.count()

    def showEvent(self, event) -> None:  # noqa: N802 - counted once it's seen: a folder of long recordings is a lot
        super().showEvent(event)
        if not self._counted:
            self.count()

    def count(self) -> None:
        from pathlib import Path

        from sprigcast.core import workers
        from sprigcast.output import storage

        self._counted = True
        folder = Path(self.folder_edit.text().strip() or ".")
        self._counting = workers.run(lambda: storage.folder_size(folder) if folder.is_dir() else 0, name="folder-size")
        self._poll.start()

    def _answered(self) -> None:
        for name, into in (("_asked", "_space"), ("_counting", "_used")):
            asked = getattr(self, name)
            if asked is None or not asked.done():
                continue
            setattr(self, name, None)
            try:
                setattr(self, into, asked.result())
            except Exception:  # noqa: BLE001 (a drive that went away: nothing said about it)
                setattr(self, into, None)
        if self._asked is None and self._counting is None:
            self._poll.stop()
        self.say_left()

    def say_left(self) -> None:
        from sprigcast.app.garden_check import disk_low, recording_hours
        from sprigcast.output import storage

        known = self._space is not None and self._space[1] > 0
        self.drive_row.setVisible(known)
        if not known:
            return
        free, total = self._space
        hours = recording_hours(free / 2**30, self.kbps())
        low = disk_low(free / 2**30, hours)
        self.bar.setValue(round(1000 * (1 - free / total)))
        self.bar.setStyleSheet(f"QProgressBar {{ background: {theme.TRACK}; border: none; border-radius: 3px; }}"
                               f"QProgressBar::chunk {{ background: {theme.WARN if low else theme.ACCENT};"
                               " border-radius: 3px; }")
        self.free.setText(tt("{size} free", size=storage.size_text(free)))
        left = "" if hours is None else tr("about {n} hours", n=int(hours)) if hours >= 2 else \
            tr("about {n} minutes", n=int(hours * 60))
        self.left.setText(left[:1].upper() + left[1:])
        self.drive_row.setToolTip("" if self._used is None else
                                  tr("{size} in this folder", size=storage.size_text(self._used)))

    def apply_to(self, collection: SceneCollection) -> None:
        collection.recording.keep_screenshots = self.keep_screenshots.currentData()
        collection.recording.keep_clips = self.keep_clips.currentData()


class SprigsAlone(QWidget):
    """Sprigs on Their Own: which cameras, screens and phones also record to a file of their own (leaf_record.py). The
    same switch as Sprig Record in a sprig's right-click menu; a pick here waits for Save."""

    def __init__(self, collection: SceneCollection):
        from sprigcast.app import leaf_record

        super().__init__()
        self.collection = collection
        self.choices = [s for s in collection.sources if leaf_record.can_record(s)]
        self.first = {s.id for s in leaf_record.recorded(collection)}
        self.picked = set(self.first)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.names = QLabel()
        self.names.setObjectName("cardRowSay")
        self.names.setTextFormat(Qt.TextFormat.PlainText)
        self.button = _pill("Choose")
        self.button.clicked.connect(self._choose)
        self.button.setEnabled(bool(self.choices))
        row.addWidget(self.names)
        row.addWidget(self.button)
        self._say()

    def _say(self) -> None:
        from sprigcast.app import leaf_record

        names = [s.name for s in self.choices if s.id in self.picked]
        self.names.setText(tr("None") if not names else names[0] if len(names) == 1 and len(names[0]) <= 18
                           else tr("{count} picked", count=len(names)))
        heard = [f"{name}: {tr('Sound: {names}', names=sound)}" for name, sound in leaf_record.summary(self.collection)
                 if name in names]
        self.setToolTip("\n".join([
            *heard, tr("Records a sprig to its own file next to the recording, so an editor gets your capture card and "
                       "webcam apart. Send a sound to it from that sound's Goes To."),
            tr("{count} of {most} at once.", count=len(names),
               most=leaf_record.most(self.collection.recording.encoder))]))

    def menu(self):
        from sprigcast.app import leaf_record
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        full = len(self.picked) >= leaf_record.most(self.collection.recording.encoder)
        for source in self.choices:
            action = menu.addAction(source.name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(source.id in self.picked)
            action.setEnabled(source.id in self.picked or not full)
            action.toggled.connect(lambda on, sid=source.id: self.pick(sid, on))
        return menu

    def _choose(self) -> None:
        menu = self.menu()
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.button.mapToGlobal(self.button.rect().bottomLeft()))

    def pick(self, source_id: str, on: bool) -> None:
        (self.picked.add if on else self.picked.discard)(source_id)
        self._say()

    def apply_to(self, collection: SceneCollection) -> None:
        from sprigcast.app import leaf_record

        for source_id in self.picked ^ self.first:  # only what was changed here (the menu may have set the rest)
            source = collection.source(source_id)
            if source is not None:
                leaf_record.set_on(source, source_id in self.picked)
        self.first = set(self.picked)


class RecordingCards(PageCards):
    """The whole page. page: its everyday cards and their boxes."""

    def __init__(self, collection: SceneCollection, page: RecordingPage, recording: bool = False,
                 record_with_live: bool | None = None):
        rec = collection.recording
        self.page, self.recording, self.collection = page, recording, collection
        self._say_later: list = []

        # What gets recorded
        # Which tracks the file keeps, each its own in an editor (user 2026-12-14); also under Tools → Sound →
        # Tracks, "In recordings": the one changed is the one kept.
        self.record_tracks = TrackPicker(collection, rec.audio_tracks)  # any of them, track 1 too (user 2026-12-15)
        self._tracks_loaded = self.record_tracks.value()
        # (creator list P1) the recording as just its sound: no picture, no video encoder (podcasts, music)
        self.sound_only = Segmented([("off", "Off"), ("wav", "WAV"), ("flac", "FLAC"), ("mp3", "MP3")], rec.sound_only)
        self.sound_only.picked.connect(page.follow_sound_only)
        # (creator list P2) each mic as its own WAV beside the recording, after its filters, for editing
        self.mic_files = Switch()
        self.mic_files.setChecked(rec.mic_files)
        self.alone = SprigsAlone(collection)
        self.record_with_live = Switch()  # the same switch as Going Live's Also Start
        self.record_with_live.setChecked(rec.record_when_live if record_with_live is None else record_with_live)
        self.live_row = line("Record when I go live", self.record_with_live,
                             tip="Recording starts with the stream and stops when it ends.")
        page.what_card.add(
            line("Sound tracks", self.record_tracks,
                 tip="Each track picked is its own track in the file, so an editor shows them apart.\nWhat goes on each "
                     "track is set in Tools → Sound → Tracks."),
            line("Sound only", self.sound_only,
                 tip="Record just the sound, with no picture: lighter, and ready for a podcast.\nWAV is the best quality, "
                     "FLAC is smaller with nothing lost, MP3 is smallest."),
            line("Each mic as its own WAV", self.mic_files,
                 tip="Each mic also gets its own WAV file beside the recording, after its filters and volume, so you can "
                     "fix one voice without the rest."),
            line("Sprigs on their own", self.alone), self.live_row)

        # Files
        self.split = QComboBox()
        for label, minutes, gb in SPLITS:
            self.split.addItem(tr("At {split_gb} GB", split_gb="4") if gb else tr(label), (minutes, gb))
        here = next((i for i, (_l, m, g) in enumerate(SPLITS) if (m, g) == (rec.split_minutes, rec.split_gb)), None)
        if here is None:  # set some other way (a file edited by hand): shown as it is
            self.split.addItem(tr("Every {split_minutes} min", split_minutes=rec.split_minutes) if rec.split_minutes
                               else tr("At {split_gb} GB", split_gb=format(rec.split_gb, "g")),
                               (rec.split_minutes, rec.split_gb))
            here = self.split.count() - 1
        self.split.setCurrentIndex(here)
        snug_combo(self.split)
        self._names()
        page.files_card.add(line("Split files", self.split, tip="A new file starts with nothing lost between them.\n"
                                 "Drives formatted FAT32 can't hold a file over 4 GB."), *self.name_rows)

        # Picture
        self.record_form = EncoderForm(rec.encoder, parent=page)
        self.same_as_stream = Switch()
        self.same_as_stream.setChecked(rec.same_as_stream)
        self.same_row = line("Same as the stream", self.same_as_stream)
        page.picture_card.add(self.same_row, at=0).add(*self.record_form.rows)

        # Where it's saved, and clips
        self.saved_to = SavedTo(collection, page.folder, self._kbps)
        self.clips = self._clips_card()
        self.cards_everyday = ([page.what_card, page.files_card], [self.saved_to, page.picture_card], [self.clips])
        self.cards_expert = ([page.what_card, page.files_card], [page.picture_card, self.record_form.fine],
                             [self.clips, self.saved_to])
        super().__init__(*self.cards_expert)  # (every card in the page at once)
        page.setParent(self)
        page.hide()
        self.set_expert(False)
        if recording:
            for card in (page.what_card, page.files_card, page.picture_card, self.saved_to):
                card.hold(True)
            self.record_form.hold(True)
            self.saved_to.change.setEnabled(False)
            page.what_card.set_say(tr("Recording now. Stop the recording to change these."))
        self.same_as_stream.toggled.connect(lambda _on: self.say_picture())
        page.bitrate.valueChanged.connect(lambda _v: (self.say_picture(), self.saved_to.say_left()))
        self.record_form.rate_control.currentIndexChanged.connect(lambda _i: self.saved_to.say_left())
        self.record_tracks.changed.connect(lambda _v: self.saved_to.say_left())
        for box in page.canvas_boxes.values():
            box.toggled.connect(lambda _on: self.saved_to.say_left())
        self.say_picture()

    def set_expert(self, on: bool) -> None:
        self.record_form.set_expert(on)
        for row in self.name_rows:
            row.setVisible(on)
        self.arrange(*(self.cards_expert if on else self.cards_everyday))

    def _kbps(self) -> int | None:
        """What a recording writes a second as the page is set now; None at a quality rather than a bitrate."""
        enc = self.record_form.values()
        if enc.rate_control == "cqp":
            return None
        shapes = sum(b.isChecked() for b in self.page.canvas_boxes.values()) or 1
        return shapes * (self.page.bitrate.value() + enc.audio_kbps * max(1, len(self.record_tracks.value())))

    def say_picture(self) -> None:
        """What a recording made while live really uses (user 12-23), read from Going Live."""
        on = self.same_as_stream.isChecked()
        self.page.picture_card.set_say(tr("Same as the stream while you're live") if on else
                                       tr("{value} kbps", value=f"{self.page.bitrate.value():,}"))
        tip = "\n".join((tr("A recording made while you're live writes what the stream sends, with no second encoder: "
                            "lighter on your computer."), stream_settings_words(self.collection)) if on else
                        (tr("Off: a recording made while you're live uses its own encoder and the settings below, which "
                            "works your computer harder."),))
        self.same_row.setToolTip(tip)
        self.same_as_stream.setToolTip(tip)

    def _names(self) -> None:
        """Expert: how recordings and clips are named."""
        from sprigcast.output import naming

        q = QSettings()
        self.filename = QLineEdit(q.value(FILENAME, naming.RECORDING_PATTERN, type=str))
        self.filename.setPlaceholderText(tr(naming.RECORDING_PATTERN))
        self.replay_prefix = QLineEdit(q.value(REPLAY_PREFIX, naming.REPLAY_PREFIX, type=str))
        self.replay_prefix.setPlaceholderText(tr(naming.REPLAY_PREFIX))
        self.filename.setFixedWidth(238)
        self.replay_prefix.setFixedWidth(150)
        self.name_rows = [line("Recording names", self.filename), line("Clip names", self.replay_prefix)]
        for box in (self.filename, self.replay_prefix):
            box.textChanged.connect(self._example)
        self._example()

    def _example(self, *_) -> None:
        from datetime import datetime

        from sprigcast.output import naming

        saved = dict(naming._patterns)
        naming.set_patterns(self.filename.text(), self.replay_prefix.text())
        when = datetime(2026, 11, 14, 19, 30, 5)
        names = f"{naming.recording_name('horizontal', when)}.mkv", f"{naming.replay_name('vertical', when)}.mkv"
        naming._patterns.update(saved)
        codes = tr("Use {date} {time} {canvas}, or {year} {month} {day} {hour} {minute} {second}.")
        for row, box, tip in zip(self.name_rows, (self.filename, self.replay_prefix),
                                 (f"{names[0]}\n{codes}", names[1]), strict=True):
            row.setToolTip(tip)
            box.setToolTip(tip)

    # Clips -----------------------------------------------------------------------------

    def _clips_card(self) -> SetCard:
        from sprigcast.app import features
        from sprigcast.app.lowend import recordings_folder

        rec = self.collection.recording
        self.clips_feature = Switch()
        self.clips_feature.setChecked(features.on("clips"))
        self.clip_seconds = number(rec.replay_seconds, *CLIP_SECONDS, "Clip length in seconds", 64)
        self.clip_shapes = Segmented([("both", "Both"), ("horizontal", "Horizontal"), ("vertical", "Vertical")],
                                     rec.clip_shapes)
        self.clip_tracks = TrackPicker(self.collection, rec.clip_tracks, with_mix=True)
        self.clips_folder = QLineEdit(rec.clips_folder)  # empty: Clips in the recordings folder
        self.clips_folder.setPlaceholderText(str(recordings_folder(self.collection) / "Clips"))
        self.clips_where = QLabel()
        self.clips_where.setObjectName("cardRowSay")
        change = _pill("Change")
        change.clicked.connect(self._pick_clips_folder)
        self.clips_default = _pill("Default")
        self.clips_default.setToolTip(tr("Back to the Clips folder inside your recordings folder"))
        self.clips_default.clicked.connect(self.clips_folder.clear)
        self.clips_on_start = Switch()
        self.clips_on_start.setChecked(rec.clips_on_start)
        self.clips_idle = QComboBox()
        for minutes, label in PAUSES:
            self.clips_idle.addItem(tt(label), minutes)
        idle = rec.clips_idle_minutes
        self.clips_idle.setCurrentIndex(max(0, self.clips_idle.findData(idle if idle in dict(PAUSES) else 15)))
        snug_combo(self.clips_idle)
        folder_row = line("Clips folder", held(self.clips_where, self.clips_default, change))
        card = SetCard("clip", "Clips").add(
            line("Keep clips ready", self.clips_feature, tip="Off: hidden from Live and nothing of it is loaded"),
            line("Length", held(self.clip_seconds, "s"),
                 tip="Your own clip length, 5 to 600 seconds (10 minutes).\nLonger clips use more disk space while clips "
                     "are ready."),
            line("Shapes", self.clip_shapes,
                 tip="Both: two files from the same moment, one wide and one tall.\nHorizontal for YouTube and highlights, "
                     "Vertical for TikTok, Shorts and Reels."),
            line("Sound", self.clip_tracks,
                 tip="Which sound a clip keeps. Clips mix is everything clips hear as one track; each track picked is\nits "
                     "own track in the file, so an editor shows them apart (game and mic only: pick those tracks).\nWhat "
                     "goes on each track is set in Tools → Sound → Tracks."),
            folder_row,
            line("Start when SprigCast opens", self.clips_on_start,
                 tip="Otherwise the first press of Clips on Live gets them ready"),
            line("Pause when unused", self.clips_idle,
                 tip="While nothing is streamed or recorded and no clip is saved, clips pause to\nsave memory and the "
                     "graphics card. They come back when you go live or record."))
        self.clips_folder.setParent(card)
        self.clips_folder.hide()

        def say_folder(*_) -> None:
            from pathlib import Path

            from sprigcast.app.settings_home import crumb

            own = self.clips_folder.text().strip()
            where = Path(own or self.clips_folder.placeholderText())
            self.clips_where.setText(crumb(where))
            folder_row.setToolTip(str(where))
            self.clips_default.setVisible(bool(own))

        def say_length(*_) -> None:
            card.set_say(tr("Saves the last {n} seconds", n=self.clip_seconds.value()) if self.clips_feature.isChecked()
                         else tr("Off"))

        self.clips_folder.textChanged.connect(say_folder)
        self.clip_seconds.valueChanged.connect(say_length)
        self.clips_feature.toggled.connect(say_length)
        say_folder()
        say_length()
        return card

    def _pick_clips_folder(self) -> None:
        start = self.clips_folder.text().strip() or self.clips_folder.placeholderText()
        path = QFileDialog.getExistingDirectory(self, tr("Save clips to"), start)
        if path:
            self.clips_folder.setText(path)

    def tracks_again(self) -> None:
        """Tools → Sound was open over Settings: its Tracks show here, unless they were picked here too."""
        if self.record_tracks.value() == self._tracks_loaded:
            self.record_tracks.set_value(self.collection.recording.audio_tracks)
            self._tracks_loaded = self.record_tracks.value()

    def apply_to(self, collection: SceneCollection) -> None:
        from sprigcast.app import features
        from sprigcast.output import naming

        rec = collection.recording
        if not self.recording:
            rec.encoder = self.record_form.values()
            self.alone.apply_to(collection)
            rec.same_as_stream = self.same_as_stream.isChecked()
            rec.split_minutes, rec.split_gb = self.split.currentData()
            rec.sound_only = self.sound_only.value() or "off"
            rec.mic_files = self.mic_files.isChecked()
            rec.record_when_live = self.record_with_live.isChecked()
            if self.record_tracks.value() != self._tracks_loaded:
                rec.audio_tracks = self.record_tracks.value()
                rec.voice_track = 3 in rec.audio_tracks
                self._tracks_loaded = self.record_tracks.value()
        self.clip_seconds.interpretText()
        rec.replay_seconds = self.clip_seconds.value()
        rec.clips_folder = self.clips_folder.text().strip()
        rec.clip_tracks = self.clip_tracks.value()
        rec.clip_shapes = self.clip_shapes.value() or "both"
        rec.clips_on_start = self.clips_on_start.isChecked()
        rec.clips_idle_minutes = int(self.clips_idle.currentData())
        features.set_on("clips", self.clips_feature.isChecked())
        self.saved_to.apply_to(collection)
        q = QSettings()
        q.setValue(FILENAME, self.filename.text().strip() or naming.RECORDING_PATTERN)
        q.setValue(REPLAY_PREFIX, self.replay_prefix.text().strip() or naming.REPLAY_PREFIX)
        apply_naming()
