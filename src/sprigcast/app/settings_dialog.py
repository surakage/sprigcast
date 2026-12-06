"""A settings form built from a source's `defaults`, used by the text source and by plugins.

str → text box (with a colour picker for keys ending in "color", Browse… for "file"/"path"),
int / float → number box, bool → checkbox.

A source class can also give:
    choices = {"language": (("en", "English"), ("es", "Spanish"))}  # a drop-down instead of a text box
              (or a function returning that list, read each time the form opens: devices plugged in now;
              a function taking one argument gets the garden, to list its sounds)
    secrets = {"api_key": "myplugin/api_key"}  # a hidden box whose value is kept DPAPI-encrypted in
              SprigCast's settings under that name, never in the garden file (so it isn't shared or exported);
    secrets_after = "language"  # where those boxes go in the form (at the end without it)
    cards = (("Voice", ("engine", "voice")), ("What Gets Read", ("chat_on",)))  # the fields on titled cards,
              in this order (a secret's key too); fields no card names go on the last one
    shows_when = {"voice": ("engine", ("system",))}  # a row shows only while that drop-down (or switch) has one
              of those values; a card whose rows are all hidden hides too
    follows = {"voice": ("engine", fn)}  # a drop-down filled by fn(that field's value), again when it changes
    card_buttons = {"Voice": (("Test Voice", fn),)}  # buttons under a card: fn(values, secrets typed, dialog)
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import BOX_HEIGHT, CardDialog, combo, field_label
from sprigcast.app.card import section as card_section
from sprigcast.core import style
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

LOOKS_ACROSS = 3  # ready-made looks a row


PICTURE_FILES = "Pictures (*.png *.gif *.webp *.apng)"
SOUND_FILES = "Sounds (*.mp3 *.wav *.ogg *.m4a *.aac *.flac *.opus)"
MEDIA_FILES = "GIFs, pictures and videos (*.gif *.png *.jpg *.jpeg *.webp *.apng *.bmp *.mp4 *.webm *.mov *.mkv *.m4v)"

LABELS = {
    "most_walkers": "Most Walkers",
    "idle_minutes": "Idle Minutes",
    "bubbles": "Show Chat Bubbles",
    "names": "Show Names",
    "only_caught": "Only Caught Critters",
    "extension_code": "Extension Code",
    "duels": "Duels",
    "stop_recording": "Stop Recording Too",
    "url": "URL",
    "file": "Local file",
    "fps": "Frames per second",
    "css": "Custom CSS",
    "mute": "Mute page sound",
    "audio_to_mixer": "Sound in the Sound card",
    "keep_running": "Keep running when hidden",
    "hide_after": "Hide after (seconds)",
    "platform_marks": "Platform colors",
    "animate_emotes": "Animated emotes",
    "chat_look": "Look",
    "text_color": "Text color",
    "card_color": "Card color",
    "hour_24": "24-hour clock",
    "time_zone": "Show time zone",
    "bubble_color": "Bubble color",
    "background_color": "Box color",
    "path": "File",
    "restart_on_show": "Restart when shown",
    "at_zero_bloom": "At zero, go to",
    "at_zero_wait": "Wait before switching",
    "at_zero_live_only": "Only while live",
    "clear_on_end": "Show nothing when it ends",
    "play_on_start": "Play when SprigCast opens",
    "save_polaroid_copy": "Save a polaroid copy",
    "freeze_screen": "Freeze the screen while it prints",
    "listen_to": "Mic",
    "save_srt": "Save Captions Beside Recordings",
    "player_cc": "Closed Captions in the Stream (CC Button)",
    "words_to_know": "Words To Know",
    "speech_model": "Speech Model",
    "caption_style": "Caption Style",
    "word_color": "Spoken Word Color",
    "word_on": "Light the Newest Word",
    "word_fill": "Keep Said Words Lit",
    "text_outline": "Outline",
    "text_shadow": "Shadow",
    "box_opacity": "Box Opacity",
    "words_per_line": "Words per Line",
    "place": "Place",
    "text_scale_tall": "Text Size (Vertical)",
    "font_weight": "Weight",
    "corner_sizes": "Corner Sizes",
    "bar_color": "Accent Bar Color",
    "on_screen": "Show on Screen",
    "color": "Color",
    "peak_color": "Peak color",
    "talk_at": "Talks above (dB)",
    "yell_at": "Yells above (dB)",
    "hold": "Hold (seconds)",
    "idle_picture": "Idle picture",
    "talk_picture": "Talk picture",
    "look": "Style",
    "text_size": "Size",
    "all_caps": "All caps",
    "align": "Alignment",
    "outline_color": "Outline color",
    "capture": "Replay",
    "corner": "In the corner",
    "corner_at": "Corner",
    "corner_size": "Corner size (%)",
    "replay_sound": "Replay sound",
    "sound_level": "Sound level (%)",
    "accent_color": "Accent color",
    "font": "Font",
    "text_scale": "Text size",
    "corners": "Corners",
    "custom_look": "Custom look",
    "show_dot": "Show dot",
    "show_date": "Show date",
    "show_label": "Show label",
    "show_art": "Show cover",
    "show_album": "Show album",
    "show_time": "Show time",
    "messages": "Messages",
    "bar_height": "Bar Height",
    "border": "Border",
    "border_color": "Border color",
    "border_width": "Border width",
    "cover_at": "Cover art",
    "cover_size": "Cover size",
    "cover_place": "Cover place",
    "follow": "Category from",
    "effects": "Screen effects",
    "exercises": "Exercises",
    "grace": "Grace before an exercise",
    "exercise_bloom": "Bloom for exercises",
    "switch_back": "Switch back when done",
    "most_exercises": "Most exercises per stream",
    "waiting_effects": "Effects that can wait",
    "effect_gap": "Gap between effects",
    "chat_replies": "Chat replies",
    "show_tracker": "Show what's owed",
    "chat_throws": "Typing !catch throws a Jar",
    "chat_cooldown": "Seconds between a viewer's throws",
    "jar_rewards": "Jar channel point rewards",
    "jar_cost": "Jar cost",
    "honey_cost": "Honey Jar cost",
    "moon_cost": "Moon Jar cost",
    "jar_title": "Jar reward name",
    "honey_title": "Honey Jar reward name",
    "moon_title": "Moon Jar reward name",
    "wait_min": "Shortest wait between visits",
    "wait_max": "Longest wait between visits",
    "first_only": "Only the first catch counts",
    "catch_cap": "Highest catch chance",
    "guardian_cap": "Highest catch chance for Guardians",
    "glimmer_odds": "Glimmer odds (1 in)",
    "common_share": "Common visits",
    "uncommon_share": "Uncommon visits",
    "rare_share": "Rare visits",
    "guardian_share": "Guardian visits",
    "guardians_per_month": "Guardian visits per month",
    "journal_entry": "Say the Field Journal entry",
    "catch_again": "Catch Again (Already Caught)",
    "say_misses": "Say misses",
    "per_message": "Per message",
    "on_screen": "On screen",
    "show_for": "Show for",
    "animate": "Moving emotes",
    "movement": "Movement",
    "move_float": "Float",
    "move_slide": "Slide",
    "move_zoom": "Zoom",
    "move_bounce": "Bounce",
    "move_spiral": "Spiral",
    "move_wobble": "Wobble",
    "platform_twitch": "Twitch",
    "platform_youtube": "YouTube",
    "platform_kick": "Kick",
    "plain_emoji": "Plain emoji",
    "claim_title": "Claim title",
    "claimed_title": "Claimed title",
    "claimed_words": "Claimed words",
    "say_refunds": "Say refunds",
    "cost": "Cost",
    "checked_words": "Checked-in words",
    "say_already": "Say already",
    "already_words": "Already words",
    "say_winner": "Say the winner",
    "names_on_card": "Names on the card",
    "engine": "Voice Service",
    "voice": "Voice",
    "speed": "Speed",
    "piper_program": "Piper Program",
    "piper_voice_file": "Piper Voice File",
    "elevenlabs_key": "ElevenLabs Key",
    "polly_key_id": "Access Key ID",
    "polly_secret": "Secret Access Key",
    "polly_region": "Region",
    "azure_key": "Speech Key",
    "azure_region": "Region",
    "google_key": "API Key",
    "watson_key": "API Key",
    "watson_url": "Service URL",
    "gemini_key": "API Key",
    "acapela_email": "Email",
    "acapela_password": "Password",
    "cereproc_account": "Account ID",
    "cereproc_password": "Password",
    "ttsmonster_key": "API Token",
    "backup_on": "Backup Voice",
    "backup_voice": "Backup Uses",
    "chat_on": "Read Chat",
    "chat_who": "Who",
    "chat_mode": "Which Messages",
    "chat_command": "Command",
    "say_name": "Say Who",
    "reward_on": "Read a Reward",
    "reward": "Reward",
    "alerts_on": "Read Cheers and Resubs",
    "skip_links": "Skip Links",
    "max_letters": "Longest Message",
    "viewer_wait": "Wait per Viewer",
    "blocked_words": "Never Read",
    "monthly_reset": "Reset Each Month",
    "places": "Places",
    "holder_title": "Holder title",
    "base_cost": "Base cost",
    "each_capture_adds": "Each capture adds",
    "price_mode": "Price goes up by",
    "mods_may_take_it": "Moderators may take it",
    "multiply_by": "Multiply by",
    "highest_cost": "Highest cost",
    "round_to": "Round up to",
    "holder_challenged": "Holder must be challenged",
    "cooldown": "Cooldown per viewer",
    "you_may_take_it": "You may take it",
    "new_each_stream": "New crown each stream",
    "chat_says": "Chat says",
    "capture_words": "Capture words",
    "refund_words": "Refund words",
    "winner_words": "Winner words",
    "card_seconds": "Card seconds",
    "follow_on": "Follow alerts",
    "follow_text": "Follow words",
    "follow_sound": "Follow sound",
    "follow_media": "Follow picture",
    "sub_on": "Sub alerts",
    "sub_text": "Sub words",
    "sub_sound": "Sub sound",
    "sub_media": "Sub picture",
    "resub_on": "Resub alerts",
    "resub_text": "Resub words",
    "resub_sound": "Resub sound",
    "resub_media": "Resub picture",
    "gift_on": "Gift alerts",
    "gift_text": "Gift words",
    "gift_sound": "Gift sound",
    "gift_media": "Gift picture",
    "cheer_on": "Cheer alerts",
    "cheer_text": "Cheer words",
    "cheer_sound": "Cheer sound",
    "cheer_media": "Cheer picture",
    "raid_on": "Raid alerts",
    "raid_text": "Raid words",
    "raid_sound": "Raid sound",
    "raid_media": "Raid picture",
    "redeem_on": "Redeem alerts",
    "redeem_text": "Redeem words",
    "redeem_sound": "Redeem sound",
    "redeem_media": "Redeem picture",
    "min_bits": "Fewest Bits",
    "text_at": "Words At",
    "media_size": "Picture Size",
    "min_raid": "Fewest Raiders",
}


def _label(key: str) -> str:
    return LABELS.get(key) or key.replace("_", " ").capitalize()


FIELD_RADIUS = 16
FORM_STYLE = (
    f"QLineEdit, QSpinBox, QDoubleSpinBox {{ background: {theme.CHROME}; color: {theme.TEXT};"
    f" border: 1px solid {theme.EDGE_STRONG}; border-radius: {FIELD_RADIUS}px; padding: 6px 14px; min-height: 22px; }}"
    f"QPlainTextEdit {{ background: {theme.CHROME}; color: {theme.TEXT}; border: 1px solid {theme.EDGE_STRONG};"
    " border-radius: 14px; padding: 6px 8px; }"
    f"QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}"
    "QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button"
    " { width: 0px; border: none; }"  # type a number or use the wheel: the tiny square arrows broke the round end
    "#formTabs::pane { border: none; top: 0px; }"
    "#formTabs > QTabBar::tab { margin: 0 6px 10px 0; }"
)


def _form(parent: QWidget | None = None) -> QFormLayout:
    form = QFormLayout(parent) if parent is not None else QFormLayout()
    form.setContentsMargins(0, 0, 0, 0)
    form.setHorizontalSpacing(16)
    form.setVerticalSpacing(12)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def _paged() -> QWidget:
    """A tab's page: its fields on one section card."""
    page = QWidget()
    holder = QVBoxLayout(page)
    holder.setContentsMargins(0, 0, 0, 0)
    holder.addWidget(card_section()[0])
    holder.addStretch(1)
    return page


def _name(text: str) -> QLabel:
    """A field's name, level with the middle of a one-line box (and the first line of a bigger one)."""
    label = field_label(tr(text))
    label.setStyleSheet(label.styleSheet() + " padding-top: 9px;")
    label.setMinimumHeight(BOX_HEIGHT)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    return label


class SettingsDialog(CardDialog):
    def __init__(self, title: str, defaults: dict[str, Any], settings: dict[str, Any], parent: QWidget | None = None,
                 cls: type | None = None, collection: Any = None, grab: Any = None):
        """A source class may also give: `ranges` {key: (least, most, step, suffix)} for a slider beside the number,
        `looks` {name: settings} for ready-made choices to start from, and `preview = True` for a live Preview
        card (grab: its pictures, app/source_preview.py DraftGrab; None for no preview)."""
        super().__init__(title, parent, width=560)
        self.setStyleSheet(FORM_STYLE)
        self.collection = collection
        self.ranges: dict[str, tuple] = dict(getattr(cls, "ranges", None) or {})
        self.looks: dict[str, dict] = dict(getattr(cls, "looks", None) or {})
        self._kept = {k: v for k, v in settings.items() if k not in defaults}  # what the form doesn't show
        self.choices: dict[str, Any] = dict(getattr(cls, "choices", None) or {})
        self.secrets: dict[str, str] = dict(getattr(cls, "secrets", None) or {})
        self.placeholders: dict[str, str] = dict(getattr(cls, "placeholders", None) or {})  # shown when empty
        self.secret_fields: dict[str, QLineEdit] = {}
        secrets_after = getattr(cls, "secrets_after", None)  # the field the secrets follow (else at the end)
        hides = set(getattr(cls, "form_hides", None) or ()) - set(getattr(cls, "form_shows", None) or ())
        defaults = {k: v for k, v in defaults.items() if k not in hides}  # drawn from their defaults (text plugins)
        self.defaults = defaults
        self._opened_with = {k: settings.get(k, v) for k, v in defaults.items()}  # for the log line on OK
        self.fields: dict[str, Any] = {}
        self.look_note: QLabel | None = None
        styled = [k for k in style.style_keys(defaults) if k not in self.secrets]
        if len(styled) < 2 or len(styled) == len(defaults):  # a colour or two alone stays on one page
            styled = []
        outer = self.body
        self.rows: dict[str, tuple[QFormLayout, QWidget]] = {}  # key -> (its form, its widget): shown or hidden
        self.card_frames: dict[str, tuple[Any, list[str]]] = {}
        cards = tuple(getattr(cls, "cards", None) or ())
        if cards:  # titled cards of their own (a plugin with many fields: grouped, not one long list); its colours sit
            # on the cards it names them on (Chat Walkers on build 51 lost its Connect card to the Style tab: Dew)
            self._carded(cls, cards, defaults, settings)
            self.ok = self.add_buttons(tr("Save"))
            return
        if styled:  # each page's fields on a section card of their own (user 2026-11-25: no flat areas)
            tabs = QTabWidget()
            tabs.setObjectName("formTabs")
            page, style_page = _paged(), _paged()
            form, style_form = _form(), _form()
            page.layout().itemAt(0).widget().layout().addLayout(form)
            style_page.layout().itemAt(0).widget().layout().addLayout(style_form)
            tabs.addTab(page, tr("Settings"))
            tabs.addTab(style_page, tr("Style"))
            outer.addWidget(tabs)
        else:
            form = _form()
            style_form = form
            self.section().addLayout(form)
        for key, default in defaults.items():
            value = settings.get(key, default)
            widget = self._field(key, default, value)
            (style_form if key in styled else form).addRow(_name(_label(key)), widget)
            if key == "custom_look":
                self.look_note = QLabel()
                self.look_note.setWordWrap(True)
                self.look_note.setStyleSheet(f"color: {theme.MUTED}")
                keep = self.look_note.sizePolicy()  # its room stays when it's empty: the dialog doesn't resize as
                keep.setRetainSizeWhenHidden(True)  # you type (Qt couldn't fit the new size on the PC, 2026-11-18)
                self.look_note.setSizePolicy(keep)
                self.look_note.setMinimumHeight(self.look_note.fontMetrics().lineSpacing() * 2)
                style_form.addRow("", self.look_note)
                widget.textChanged.connect(self._check_look)
                self._check_look()
            if key == secrets_after:
                self._add_secrets(form)
        if secrets_after not in defaults:
            self._add_secrets(form)
        if styled:
            reset = QPushButton(tr("Reset style"))
            reset.setStyleSheet(theme.button_style(16, "7px 16px"))
            reset.setAutoDefault(False)
            reset.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # Enter never resets the style: it means OK
            reset.clicked.connect(lambda: self._reset_style(styled))
            style_form.addRow("", reset)
        if "text" in defaults:
            tip = QLabel(tr("{time}, {time12} and {date} show a live clock. A file's text replaces Text when set."))
            tip.setWordWrap(True)
            tip.setStyleSheet(f"color: {theme.MUTED}")
            form.addRow("", tip)
        if "css" in defaults and "url" in defaults:
            tip = QLabel(tr("A local file is used instead of the URL when set. With Sound in the Sound card, the page's "
                         "sound gets its own volume, mute and ducking there; off, it plays on your desktop audio. "
                         "Keep running when hidden keeps alerts connected while another bloom is on."))
            tip.setWordWrap(True)
            tip.setStyleSheet(f"color: {theme.MUTED}")
            form.addRow("", tip)
        if "hide_after" in defaults and "bubble_color" in defaults:  # the chat source
            tip = QLabel(tr("Shows the chats you picked in the Chat panel (⋯ → Channels…). Hide after 0 keeps "
                         "messages up. A color ending in 00 is see-through."))
            tip.setWordWrap(True)
            tip.setStyleSheet(f"color: {theme.MUTED}")
            form.addRow("", tip)
        if self.looks:
            self._add_looks()
        self.ok = self.add_buttons(tr("Save"))
        if grab is not None and getattr(cls, "preview", False):
            from sprigcast.app.source_preview import add_preview

            add_preview(self, grab, lambda: {**self._kept, **self.values()}, beside=True)
        text = self.fields.get("text")
        if isinstance(text, (QLineEdit, QPlainTextEdit)):  # a text source: type straight away
            text.selectAll()
            text.setFocus()

    def _carded(self, cls: type, cards: tuple, defaults: dict[str, Any], settings: dict[str, Any]) -> None:
        """The fields on titled cards (`cards`), rows shown by `shows_when`, drop-downs filled by `follows`."""
        named = {key for _title, keys in cards for key in keys}
        leftover = [k for k in defaults if k not in named] + [k for k in self.secrets if k not in named]
        buttons = dict(getattr(cls, "card_buttons", None) or {})
        self.card_notes: dict[str, tuple[QLabel, Any]] = {}  # card title -> (its status line, fn() -> (ok, words))
        follows = getattr(cls, "follows", None)  # a dict of drop-downs (not a twin's `follows` property)
        self.follows: dict[str, tuple[str, Any]] = dict(follows) if isinstance(follows, dict) else {}
        self.shows_when: dict[str, tuple[str, tuple]] = dict(getattr(cls, "shows_when", None) or {})
        for key, (source, fill) in self.follows.items():  # a drop-down you can also type in (a voice id of your own)
            self.choices.setdefault(key, ())
        for index, (title, keys) in enumerate(cards):
            keys = list(keys) + (leftover if index == len(cards) - 1 else [])
            frame, box = card_section(tr(title))
            form = _form()
            box.addLayout(form)
            for key in keys:
                if key in self.secrets:
                    edit = QLineEdit(read_secret(self.secrets[key]))
                    edit.setEchoMode(QLineEdit.EchoMode.Password)
                    if key in self.placeholders:
                        edit.setPlaceholderText(tr(self.placeholders[key]))
                    self.secret_fields[key] = edit
                    widget: QWidget = edit
                elif key in defaults:
                    widget = self._field(key, defaults[key], settings.get(key, defaults[key]))
                    if key in self.follows and isinstance(widget, QComboBox):
                        widget.setEditable(True)
                        if key in self.placeholders and widget.lineEdit() is not None:
                            widget.lineEdit().setPlaceholderText(tr(self.placeholders[key]))
                else:
                    continue
                form.addRow(_name(_label(key)), widget)
                self.rows[key] = (form, widget)
            for text, job in buttons.get(title, ()):
                button = QPushButton(tr(text))
                button.setStyleSheet(theme.button_style(16, "7px 16px"))
                button.setAutoDefault(False)  # Enter means Save
                button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                button.clicked.connect(lambda _=False, j=job: (j(self.values(), self.typed_secrets(), self),
                                                               self._card_notes()))
                form.addRow("", button)
            read = (getattr(cls, "card_status", None) or {}).get(title)
            if read is not None:  # "Connected" or what is wrong, under the card's buttons (read on open and on a press)
                note = QLabel()
                note.setObjectName("cardStatus")
                form.addRow("", note)
                self.card_notes[title] = (note, read)
            self.body.addWidget(frame)
            self.card_frames[title] = (frame, [k for k in keys if k in self.rows])
        names = [form.labelForField(widget) for form, widget in self.rows.values()]
        widest = max((n.sizeHint().width() for n in names if n is not None), default=0)
        for name in names:  # one column for the names on every card: the boxes line up down the form
            if name is not None:
                name.setMinimumWidth(widest)
        for key, (source, fill) in self.follows.items():
            self._refill(key, fill, self._value_of(source))
        self._filled_for = {key: self._value_of(source) for key, (source, _) in self.follows.items()}
        watched = {source for source, _ in self.follows.values()} | {w for w, _ in self.shows_when.values()}
        for source in watched:
            widget = self.fields.get(source)
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(lambda _=0: self._follow())
            elif isinstance(widget, QCheckBox):
                widget.toggled.connect(lambda _=False: self._follow())
        self._show_rows()
        self._card_notes()

    def _card_notes(self) -> None:
        """Each card's status line: green "Connected" when linked, else the plain words of what is wrong."""
        for note, read in getattr(self, "card_notes", {}).values():
            try:
                linked, words = read()
            except Exception:  # a status that can't be read says nothing rather than breaking the form
                linked, words = False, ""
            note.setText(tr(words or ("Connected" if linked else "Not connected")))
            note.setStyleSheet(f"color: {theme.ACCENT if linked else theme.BAD}; font-weight: 700;")

    def _value_of(self, key: str) -> Any:
        return self.values().get(key)

    def _refill(self, key: str, fill, value: Any, keep: bool = True) -> None:
        """Fill a `follows` drop-down for that value. keep: the one picked stays (the form opening); a new value
        (another voice service) starts at its first choice."""
        box = self.fields.get(key)
        if not isinstance(box, QComboBox):
            return
        current = self.values().get(key) if keep else None
        try:
            options = list(fill(value))
        except Exception:  # noqa: BLE001 (a list that can't be read now: the one there stays)
            log.info("settings: a list couldn't be filled", exc_info=True)
            return
        box.blockSignals(True)
        box.clear()
        for data, label in options:
            box.addItem(str(label), data)
        index = box.findData(current)
        if index < 0 and current not in (None, "") and box.isEditable():
            box.setEditText(str(current))
        else:
            box.setCurrentIndex(max(0, index))
        box.blockSignals(False)

    def _follow(self) -> None:
        values = self.values()
        for key, (source, fill) in self.follows.items():
            if self._filled_for.get(key) != values.get(source):
                self._refill(key, fill, values.get(source), keep=False)
        self._filled_for = {key: values.get(source) for key, (source, _) in self.follows.items()}
        self._show_rows()

    def _show_rows(self) -> None:
        values = self.values()
        shown: dict[str, bool] = {}
        for key, (form, widget) in self.rows.items():
            rule = self.shows_when.get(key)
            visible = rule is None or values.get(rule[0]) in rule[1]
            form.setRowVisible(widget, visible)
            shown[key] = visible
        for frame, keys in self.card_frames.values():
            frame.setVisible(any(shown.get(k, True) for k in keys) or not keys)

    def typed_secrets(self) -> dict[str, str]:
        return {key: edit.text().strip() for key, edit in self.secret_fields.items()}

    def _add_looks(self) -> None:
        """Ready-made choices on a card of their own, above the settings: a click fills the form in."""
        from sprigcast.app.card import section

        frame, box = section(tr("Looks"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.look_buttons: dict[str, QPushButton] = {}
        for i, (name, values) in enumerate(self.looks.items()):
            button = QPushButton(name)
            button.setStyleSheet(theme.button_style(15, "6px 10px"))
            button.setAutoDefault(False)  # Enter means Save
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, v=values: self._use_look(v))
            self.look_buttons[name] = button
            grid.addWidget(button, i // LOOKS_ACROSS, i % LOOKS_ACROSS)  # even columns: never wider than the card
        box.addLayout(grid)
        self.body.insertWidget(1, frame)  # under the heading

    def _use_look(self, values: dict) -> None:
        for key, value in values.items():
            if key in self.fields:
                self._set(key, value)

    def _check_look(self) -> None:
        """Name the custom look lines that are skipped (they fall back to the plugin's own look)."""
        edit = self.fields.get("custom_look")
        if self.look_note is None or edit is None:
            return
        problems = style.look_problems(edit.toPlainText())
        self.look_note.setText("Skipped: " + "; ".join(problems) if problems else "")
        self.look_note.setVisible(bool(problems))

    def _reset_style(self, keys: list[str]) -> None:
        for key in keys:
            self._set(key, self.defaults[key])

    def _set(self, key: str, value: Any) -> None:
        widget = self.fields[key]
        if isinstance(widget, QComboBox):
            index = widget.findData(value)
            if index >= 0:
                widget.setCurrentIndex(index)
            elif widget.isEditable():
                widget.setEditText(str(value))
        elif isinstance(widget, QCheckBox):
            widget.setChecked(bool(value))
        elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            widget.setValue(value)
        elif isinstance(widget, QPlainTextEdit):
            widget.setPlainText(str(value))
        else:
            widget.setText(str(value))

    def _add_secrets(self, form: QFormLayout) -> None:
        for key in self.secrets:
            edit = QLineEdit(read_secret(self.secrets[key]))
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.secret_fields[key] = edit
            form.addRow(_name(_label(key)), edit)

    def _field(self, key: str, default: Any, value: Any) -> QWidget:
        if key == "corners" and key not in self.choices:
            self.choices[key] = style.CORNERS
        if key == "font" and isinstance(default, str) and not default.lower().endswith((".ttf", ".otf")):
            box = combo()  # a short list, typed names work too (a full font list is slow to open)
            box.setEditable(True)
            box.addItem(tr("SprigCast's own"), "")
            for family in style.FONTS[1:]:
                box.addItem(tr(family), family)
            index = box.findData(value)
            if index >= 0:
                box.setCurrentIndex(index)
            else:
                box.setEditText(str(value))
            self.fields[key] = box
            return box
        if key == "text_scale":
            box = QSpinBox()
            box.setRange(50, 200)
            box.setSingleStep(10)
            box.setSuffix(" %")
            box.setValue(min(200, max(50, int(value or 100))))
            self.fields[key] = box
            return box
        if key in self.choices:
            options = self.choices[key]
            try:
                options = list(_list_of(options, self.collection) if callable(options) else options)
            except Exception:
                options = []
            box = combo()
            for data, label in options:
                box.addItem(str(label), data)
            index = box.findData(value)
            if index < 0 and value not in (None, ""):  # a device that isn't plugged in now stays picked
                box.addItem(str(value), value)
                index = box.count() - 1
            box.setCurrentIndex(max(0, index))
            self.fields[key] = box
            return box
        if isinstance(default, bool):
            box = QCheckBox()
            box.setMinimumHeight(BOX_HEIGHT)  # level with its name
            box.setChecked(bool(value))
            self.fields[key] = box
            return box
        if isinstance(default, int) and key in self.ranges:  # a slider to drag, the number beside it to type
            least, most, step, suffix = self.ranges[key]
            box = QSpinBox()
            box.setRange(int(least), int(most))
            box.setSingleStep(int(step))
            box.setSuffix(suffix)
            box.setFixedWidth(104)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(int(least), int(most))
            slider.setSingleStep(int(step))
            slider.setAccessibleName(_label(key))
            try:
                box.setValue(int(value))
            except (TypeError, ValueError):
                box.setValue(int(default))
            slider.setValue(box.value())
            slider.valueChanged.connect(box.setValue)
            box.valueChanged.connect(slider.setValue)
            self.fields[key] = box
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(12)
            layout.addWidget(slider, 1)
            layout.addWidget(box)
            return row
        if isinstance(default, int):
            box = QSpinBox()
            box.setRange(-100000, 100000)
            box.setValue(int(value))
            self.fields[key] = box
            return box
        if isinstance(default, float):
            box = QDoubleSpinBox()
            box.setRange(-100000.0, 100000.0)
            box.setDecimals(2)
            box.setValue(float(value))
            self.fields[key] = box
            return box
        if key in ("text", "css", "custom_look", "messages", "effects", "exercises"):
            edit = QPlainTextEdit(str(value))
            edit.setFixedHeight(110 if key in ("custom_look", "messages", "effects", "exercises") else 80)
            if key in self.placeholders:
                edit.setPlaceholderText(tr(self.placeholders[key]))
            if key == "custom_look":
                edit.setTabChangesFocus(True)  # Tab goes on to the next box, as everywhere else in the form
                edit.setPlaceholderText(tr("text: #fff8e7\ncard: #10201880\ncorners: leaf\nhide: date"))
            self.fields[key] = edit
            return edit
        edit = QLineEdit(str(value))
        if key in self.placeholders:
            edit.setPlaceholderText(tr(self.placeholders[key]))
        self.fields[key] = edit
        if key.endswith("color"):
            return self._color_row(edit, optional=default == "")
        if key in ("file", "path"):
            return self._with_button(edit, tr("Browse…"), lambda: self._pick_file(edit))
        if key.endswith("_picture"):
            return self._with_button(edit, tr("Browse…"), lambda: self._pick_file(edit, PICTURE_FILES))
        if key.endswith("_sound"):
            return self._with_button(edit, tr("Browse…"), lambda: self._pick_file(edit, SOUND_FILES))
        if key.endswith("_media"):
            return self._with_button(edit, tr("Browse…"), lambda: self._pick_file(edit, MEDIA_FILES))
        if key == "folder":
            return self._with_button(edit, tr("Browse…"), lambda: self._pick_folder(edit))
        return edit

    @staticmethod
    def _with_button(edit: QLineEdit, text: str, slot) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(edit, 1)
        button = QPushButton(tr(text))
        button.setStyleSheet(theme.button_style(16, "7px 14px"))
        button.setAutoDefault(False)  # Enter means OK, not Pick… or Browse…
        button.clicked.connect(slot)
        layout.addWidget(button)
        return row

    def _color_row(self, edit: QLineEdit, optional: bool = False) -> QWidget:
        """A color: its swatch (click to pick), its code to type or paste, and Clear when it may be left empty."""
        from sprigcast.app.color_picker import Swatch, color_of

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        swatch = Swatch(edit.text(), 34, width=56)
        swatch.setToolTip(tr("Pick a color"))
        swatch.clicked.connect(lambda: self._pick_color(edit))
        edit.textChanged.connect(lambda text: swatch.show_color(color_of(text) if text.strip() else QColor()))
        swatch.show_color(color_of(edit.text()) if edit.text().strip() else QColor())
        layout.addWidget(swatch)
        layout.addWidget(edit, 1)
        if optional:
            clear = QPushButton(tr("Clear"))
            clear.setStyleSheet(theme.button_style(16, "7px 14px"))
            clear.setAutoDefault(False)
            clear.clicked.connect(edit.clear)
            layout.addWidget(clear)
        return row

    def _pick_color(self, edit: QLineEdit) -> None:
        from sprigcast.app.color_picker import color_of, hex_of, pick_color

        current = color_of(edit.text())
        color = pick_color(current if current.isValid() else "#ffffff", self, tr("Color"))
        if color.isValid():
            edit.setText(hex_of(color))

    def _pick_file(self, edit: QLineEdit, types: str = "") -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose file"), edit.text(), tr(types))
        if path:
            edit.setText(path)

    def _pick_folder(self, edit: QLineEdit) -> None:
        from PySide6.QtWidgets import QFileDialog

        path = QFileDialog.getExistingDirectory(self, tr("Choose folder"), edit.text())
        if path:
            edit.setText(path)

    def accept(self) -> None:
        for key, edit in self.secret_fields.items():
            save_secret(self.secrets[key], edit.text().strip())
        changed = sorted(k for k, v in self.values().items() if v != self._opened_with.get(k))
        log.info("settings %r: OK, changed %s", self.windowTitle(), ", ".join(changed) or "nothing")
        super().accept()

    def values(self) -> dict[str, Any]:
        out = {}
        for key, widget in self.fields.items():
            if isinstance(widget, QComboBox) and widget.isEditable():
                typed = widget.currentText().strip()
                index = widget.findText(typed)
                out[key] = widget.itemData(index) if index >= 0 else typed
            elif isinstance(widget, QComboBox):
                out[key] = widget.currentData()
            elif isinstance(widget, QCheckBox):
                out[key] = widget.isChecked()
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                out[key] = widget.value()
            elif isinstance(widget, QPlainTextEdit):
                out[key] = widget.toPlainText()
            else:
                out[key] = widget.text()
        return out


def _list_of(fn, collection) -> Any:
    """A choices function's list: given the garden when it takes an argument."""
    import inspect

    try:
        takes = bool(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        takes = False
    return fn(collection) if takes else fn()


def read_secret(name: str) -> str:
    """A secret a plugin keeps in SprigCast's settings (see `secrets` above), decrypted; "" if none."""
    from PySide6.QtCore import QSettings

    from sprigcast.control import secret_store

    saved = QSettings().value(name, "")
    return secret_store.unprotect(saved) if isinstance(saved, str) and saved else ""


def save_secret(name: str, value: str) -> None:
    from PySide6.QtCore import QSettings

    from sprigcast.control import secret_store

    if value:
        QSettings().setValue(name, secret_store.protect(value))
    else:
        QSettings().remove(name)
