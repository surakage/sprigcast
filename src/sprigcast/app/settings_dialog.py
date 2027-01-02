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
    unshown = ("old_key",)  # settings kept as saved but shown on no card (carded forms only)
    shows_when = {"voice": ("engine", ("system",))}  # a row shows only while that drop-down (or switch) has one
              of those values; a card whose rows are all hidden hides too
    follows = {"voice": ("engine", fn)}  # a drop-down filled by fn(that field's value), again when it changes
    card_buttons = {"Voice": (("Test Voice", fn),)}  # buttons under a card: fn(values, secrets typed, dialog)
"""

from __future__ import annotations

import functools
import html
import logging
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon
from PySide6.QtWidgets import (
    QFormLayout,
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGraphicsOpacityEffect,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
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

from sprigcast.app import command_box, settings_parts, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import BOX_HEIGHT, CardDialog, combo, field_label, section_title, snug_combo
from sprigcast.app.card import section as card_section
from sprigcast.app.leaf_pops import NUMBER_STYLE, _number, crisp_pill
from sprigcast.app.number_text import CountBox, DecimalBox
from sprigcast.app.live_stage import Switch
from sprigcast.app.media_dialog import Choice
from sprigcast.app.segmented import segmented_style
from sprigcast.core import style
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

LOOKS_ACROSS = 3  # ready-made looks a row
FORM_WIDTH = 440
TAB_LEFT, TAB_RIGHT = 340, 500  # (user 2026-12-06) the wide plugin pop-up: Preview and tabs | one tab


PICTURE_FILES = "Pictures (*.png *.gif *.webp *.apng)"
SOUND_FILES = "Sounds (*.mp3 *.wav *.ogg *.m4a *.aac *.flac *.opus)"
MEDIA_FILES = "GIFs, pictures and videos (*.gif *.png *.jpg *.jpeg *.webp *.apng *.bmp *.mp4 *.webm *.mov *.mkv *.m4v)"

LABELS = {
    # Break & End Guard (user 2026-12-05 "one long list"): its titled cards
    "every": "Every",
    "warn": "Warning",
    "break_minutes": "Break Length",
    "auto_break": "Start Breaks by Themselves",
    "halfway": "One Break at Halfway",
    "show_break_in": "Show Break In",
    "break_bloom": "Break Bloom",
    "back_to": "Back To",
    "limit": "Stream Limit",
    "end_warn": "End Warning",
    "goodbye_minutes": "Goodbyes",
    "goodbye_bloom": "Goodbye Bloom",
    "end_bloom": "Ending Bloom",
    "auto_end": "Switch to Ending",
    "go_offline": "End the Stream by Itself",
    "break_ads": "Ads on Breaks",
    "end_ad": "Ad at the End",
    "ad_seconds": "Ad Length",
    "no_ad_wait": "No-Ad Wait",
    "raid_to": "Raid These First",
    "raid_followed": "Raid Channels I Follow",
    "raid_category": "Raid My Category",
    "raid_clip": "Play a Raid Clip",
    "viewer_raid_picks": "Viewer Raid Picks",
    "raid_pick_cost": "Raid Pick Cost",
    "start_bloom": "Starting Soon Bloom",
    "tiktok_after_starting": "TikTok After Starting",
    "tiktok_breaks": "TikTok Off on Breaks",
    "tiktok_off_at_ending": "TikTok Off at Ending",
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
    "stop_recording": "Stop Recording Too",
    "claim_title": "Claim title",
    "claimed_title": "Claimed title",
    "claimed_words": "Claimed words",
    "say_refunds": "Say refunds",
    "monthly_reset": "Reset Each Month",
    "places": "Places",
    "most_walkers": "Most Walkers",
    "idle_minutes": "Idle Minutes",
    "bubbles": "Show Chat Bubbles",
    "names": "Show Names",
    "only_caught": "Only Caught Critters",
    "extension_code": "Extension Code",
    "duels": "Duels",
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "done_text": "End Message",
    "restart_on_show": "Auto Restart",
    "vine": "Progress Bar",
    "hide_when_stopped": "Auto Hide",
    "text_scale": "Text Size",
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
    "corners": "Corners",
    "custom_look": "Style Rules",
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
    "at_zero_bloom": "At zero, go to",
    "at_zero_wait": "Wait before switching",
    "at_zero_live_only": "Only while live",
    "cost": "Cost",
    "checked_words": "Checked-in words",
    "say_already": "Say already",
    "already_words": "Already words",
    "say_winner": "Say the winner",
    "names_on_card": "Names on the card",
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
    "first_catch_only": "Only the first catch counts",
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
    "tell_misses": "Say misses",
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
    "platform_tiktok": "TikTok",
    "plain_emoji": "Plain emoji",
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
    "card_seconds": "Hide After",
    "on_screen": "On Screen",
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
    "save_srt": "Save Captions Beside Recordings",
    "player_cc": "Closed Captions (CC Button)",  # fits the 440 px pop-up beside its switch
    # (user 2026-12-05 "all plugins need a v1 makeover") names on every plugin's cards
    "hw_decode": "Hardware Decoding",
    "only_live": "Only While Live",
    "raid_clips": "Play Raid Clips",
    "shortest": "Shortest",
    "longest": "Longest",
    "gap": "Gap",
    "lead": "Starts Before the Ad",
    "before_text": "Before the Ad",
    "during_text": "During the Ad",
    "last_color": "Last Seconds Color",
    "chat_cooldown": "Wait Between a Viewer's Throws",
    "every_minutes": "Every",
    "unpin_after": "Unpin After",
}


def _label(key: str) -> str:
    return LABELS.get(key) or key.replace("_", " ").capitalize()


UNIT_WORDS = {"(%)": "%", "(seconds)": "s", "(db)": "dB", "(s)": "s", "(px)": "px", "(minutes)": "min"}


def _unit_split(text: str) -> tuple[str, str]:
    """"Hide After (Seconds)" -> ("Hide After", "s"): (user 2026-12-05) a unit sits beside its box, never in a name."""
    for words, unit in UNIT_WORDS.items():
        if text.lower().endswith(" " + words):
            return text[: -len(words) - 1].rstrip(), unit
    return text, ""


def _title_label(key: str) -> str:
    """A field's name in Title Case (user rule): "Done text" reads "Done Text". A unit in it goes (_unit_split)."""
    return tt(_unit_split(_label(key))[0])


def _label_unit(key: str) -> str:
    """The unit a field's old name carried ("Sound level (%)" -> "%"), shown beside its box."""
    return _unit_split(_label(key))[1]


def _color_name(key: str) -> str:
    """A colour's name on the Colors card, where "color" goes without saying: Text, Card, Accent."""
    name = _label(key)
    if name.lower().endswith(" color") and len(name) > 6:
        name = name[:-6]
    return tt(name)


FIELD_RADIUS = 10
FORM_STYLE = (  # (mockup 54) dark fields with a clear edge and crisp words
    f"QLineEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-weight: 600;"
    f" border: 1px solid {theme.FIELD_EDGE}; border-radius: {FIELD_RADIUS}px; padding: 6px 12px; min-height: 22px; }}"
    f"QPlainTextEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-weight: 600;"
    f" border: 1px solid {theme.FIELD_EDGE}; border-radius: {FIELD_RADIUS}px; padding: 6px 8px; }}"
    f"QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}"
    "#formTabs::pane { border: none; top: 0px; }"
)
# (Petal 12-31) "Live For" in Stream Timer's empty box looked typed in: a hint is clearly quieter, still easy to read
HINT_INK = theme.reach(theme.mix(theme.FIELD, theme.MUTED, 0.7), theme.FIELD, 4.6)
FIELD_STYLE = (  # on each box itself: the card's own style would win over the dialog's
    f"QLineEdit, QPlainTextEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-size: 14px;"
    " font-weight: 700;"
    f" border: 1px solid {theme.FIELD_EDGE}; border-radius: {FIELD_RADIUS}px;"
    f" placeholder-text-color: {HINT_INK}; }}"
    "QLineEdit { padding: 6px 12px; min-height: 22px; } QPlainTextEdit { padding: 6px 8px; }"
    f"QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}"
)
NUMBER_ANY = NUMBER_STYLE.replace("QSpinBox", "QAbstractSpinBox")  # whole numbers and decimals alike
TIME_STYLE = (NUMBER_STYLE.replace("font-size: 15px", "font-size: 18px")  # (user 2026-12-03) the digits dead centre:
              .replace("padding: 6px 4px", "padding: 6px 0px 6px 2px"))
# Qt draws a spin box's text a little left of centre: a hair more room on the left puts it dead centre. Never a
# hidden prefix character for that (user 2026-12-05): on Windows a click or drag could select just that character,
# so Delete did nothing (the box refuses to lose its prefix) and typed digits went in front ("20" became "3020").
CENTRED = NUMBER_ANY.replace("padding: 6px 4px", "padding: 6px 4px 6px 6px")
COLOR_PILL_STYLE = (
    f"#colorPill {{ background: {theme.RAISED}; border: 1px solid {theme.BUTTON_EDGE}; border-radius: 19px; }}"
    "#colorPill QLineEdit { background: transparent; border: none; padding: 0; min-height: 0;"
    f" color: {theme.TEXT_BRIGHT}; font-size: 12px; font-weight: 700; }}"
)
PLATFORM_KEYS = ("youtube", "twitch", "kick", "tiktok", "other_apps")  # on/offs per place: their own card, 2 across
PLATFORM_CARD = ("each_platform", *PLATFORM_KEYS)
COUNTDOWN_KINDS = ("countdown", "countdown_timer")  # Snap's "seconds" is a short wait, not a time to count down
CLOCK_KINDS = ("countdown", "countdown_timer", "local_time", "stream_timer", "ad_break")


def _mark(cls: type | None) -> tuple[str, str]:
    """(mockup 54) the small coloured mark after the title: a blue clock on the clocks, a leaf on the rest."""
    kind = str(getattr(cls, "kind", "") or "")
    if kind in CLOCK_KINDS:
        return "clock", "#4aa8e0"
    from sprigcast.app.by_bloom import TITLE_TINTS, title_icon

    return title_icon(kind) if kind in TITLE_TINTS else ("leaf", theme.ACCENT)


class _TwoDigits(QSpinBox):
    def textFromValue(self, value: int) -> str:  # noqa: N802
        return f"{value:02d}"


class TimeBoxes(QWidget):
    """(mockup 54, user 2026-12-02) one time as Hours : Minutes : Seconds, each in its own box with its name under it.
    value() is the whole time in seconds, as the countdown keeps it."""

    PARTS = (("Hours", 24), ("Minutes", 99), ("Seconds", 99))  # (75 seconds typed is 1 minute 15: _tidy)

    def __init__(self, seconds: Any, parent: QWidget | None = None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        self.boxes: list[QSpinBox] = []
        for i, (name, most) in enumerate(self.PARTS):
            box = _TwoDigits()
            box.setRange(0, most)
            box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)  # no room kept for arrows: dead centre
            box.setStyleSheet(TIME_STYLE)
            box.setFixedSize(64, 40)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setAccessibleName(tt(name))
            box.editingFinished.connect(self._tidy)
            self.boxes.append(box)
            grid.addWidget(box, 0, i * 2)
            caption = QLabel(tt(name))
            caption.setStyleSheet(NAME_CSS.replace("14px", "13px"))
            grid.addWidget(caption, 1, i * 2, Qt.AlignmentFlag.AlignHCenter)
            if i < len(self.PARTS) - 1:
                colon = QLabel(":")
                colon.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 18px; font-weight: 800; background: transparent;")
                grid.addWidget(colon, 0, i * 2 + 1, Qt.AlignmentFlag.AlignCenter)
        self.setValue(seconds)

    def value(self) -> float:
        h, m, s = (box.value() for box in self.boxes)
        return float(min(h * 3600 + m * 60 + s, 24 * 3600 + 59 * 60 + 59))

    def _tidy(self) -> None:
        """(Dew, build 18: 75 typed in Seconds became 07) what's over 59 rolls over once the box is left."""
        if any(box.value() > 59 for box in self.boxes[1:]):
            self.setValue(self.value())

    def setValue(self, seconds: Any) -> None:  # noqa: N802
        try:
            total = int(round(max(0.0, float(seconds))))
        except (TypeError, ValueError):
            total = 0
        total = min(total, 24 * 3600 + 59 * 60 + 59)
        for box, part in zip(self.boxes, (total // 3600, total // 60 % 60, total % 60)):
            box.setValue(part)


class _TidyNumber(DecimalBox):
    """(Petal 2026-12-22) a decimal box shows only the decimals it needs: 3, 2.5, 0.25 (never 3.00)."""

    tidy = True  # False: every value with the box's decimals (a slider's box: 1.0 beside 0.5, Petal 2026-12-24)

    def plain(self, value: float) -> str:
        text = f"{value:.{self.decimals()}f}"
        if not self.tidy:
            return text
        return text.rstrip("0").rstrip(".") if "." in text else text


def _six_digits(text: str) -> str:
    """A colour code as shown: #rrggbb for one SprigCast can read (#rgb grows, #rrggbbaa loses its see-through
    part), anything else as typed."""
    from sprigcast.app.color_picker import color_of, hex_of

    text = str(text or "").strip()
    if not text:
        return ""
    color = color_of(text)
    return hex_of(color, alpha=False) if color.isValid() else text


def _solid_share(text: str) -> int | None:
    """How solid a see-through code is, as a percent (#rrggbb80 -> 50); None for a solid or unreadable one."""
    from sprigcast.app.color_picker import color_of

    color = color_of(text) if str(text or "").strip() else None
    if color is None or not color.isValid() or color.alpha() >= 255:
        return None
    return round(color.alpha() * 100 / 255)


def _with_alpha(typed: str, before: str) -> str:
    """The whole code after typing in the 6-digit box: a typed #rrggbb keeps the see-through part `before` had;
    8 digits typed or pasted win; an empty box clears it; anything else stays as typed (so it shows as wrong)."""
    from sprigcast.app.color_picker import color_of, hex_of

    typed = str(typed or "").strip()
    if not typed:
        return ""
    digits = typed.lstrip("#")
    color = color_of(typed)
    if not color.isValid() or len(digits) == 8:
        return typed
    old = color_of(before) if str(before or "").strip() else None
    if old is not None and old.isValid() and old.alpha() < 255:
        color.setAlpha(old.alpha())
    return hex_of(color)


def _step_decimals(step: float) -> int:
    """How many decimals a step needs: 0.5 -> 1, 0.25 -> 2, 0.05 -> 2, 1 -> 0."""
    text = f"{float(step):.4f}".rstrip("0").rstrip(".")
    return len(text.split(".")[1]) if "." in text else 0


# (user 12-27, Saffron's and Lilac's threads: "make sure sliders are only used for things that actually need it cause
# these are things that can just be typed") in a plugin pop-up a slider is for what you set by eye or ear (how loud,
# how big, how see-through, an effect's strength); times, counts, prices and points are typed in a box. A plugin can say so itself
# with `sliders = {...}` (always a slider) or `typed = {...}` (never one).
SLIDER_WORDS = ("volume", "loud", "sound_level", "music_level", "opacity", "alpha", "transparen", "see_through", "size",
                "scale", "strength", "amount", "blur", "shake", "bounce", "glow", "wobble")  # (Petal) judged by feel
TYPED_UNITS = ("s", "sec", "secs", "seconds", "min", "mins", "minutes", "ms", "h", "hours", "db", "points", "bits",
               "leaves", "reps", "rounds", "emotes", "viewers", "times", "letters", "words", "lines", "messages")


def takes_commas(most: float, unit: str = "") -> bool:
    return most >= 10_000 and (unit or "").strip().lower() not in ("px", "s", "min", "ms", "h", "db", "%", "kbps")


def with_commas(box: QAbstractSpinBox, unit: str = "") -> QAbstractSpinBox:
    """(Petal 12-31) a count or a price that can reach 10,000 reads with its comma; times, sizes and dB stay plain."""
    if isinstance(box, QSpinBox) and takes_commas(box.maximum(), unit):
        box.setGroupSeparatorShown(True)
        wide = box.fontMetrics().horizontalAdvance(box.textFromValue(max(box.value(), min(box.maximum(), 100_000)))) + 34
        if box.minimumWidth() == box.maximumWidth() and box.width() < wide:
            box.setFixedWidth(wide)
    return box


def wants_slider(cls, key: str, suffix: str = "") -> bool:
    """(Petal 12-27 rule) whether a plugin's number gets a slider beside its box (True) or is a typed box alone."""
    if key in (getattr(cls, "typed", None) or ()):
        return False
    if key in (getattr(cls, "sliders", None) or ()):
        return True
    if (suffix or "").strip().lower() in TYPED_UNITS:  # times, counts, prices, dB marks
        return False
    if key in (getattr(cls, "zero_words", None) or {}):  # 0 means off
        return False
    name = key.lower()  # (Petal) "%" alone isn't enough: chances, odds and speeds are typed too; a price never slides
    return not any(word in name for word in ("price", "cost", "bits", "points")) and any(w in name for w in SLIDER_WORDS)


def _decimal_slider(default: float, value: Any, least: float, most: float, step: float):
    """(user 2026-12-24 "yes on those ideas") a decimal setting as a slider in `step`s with a box beside it: the
    slider counts steps (QSlider takes whole numbers), the box shows 0.25, 1.5 or 3 and still takes any value
    typed in its range. Dragging snaps to a step; typing between steps keeps what was typed."""
    step = float(step) or 0.1
    box = _TidyNumber()
    box.tidy = False
    box.setDecimals(max(1, _step_decimals(step)))
    box.setRange(float(least), float(most))
    box.setSingleStep(step)
    try:
        box.setValue(float(value))
    except (TypeError, ValueError):
        box.setValue(float(default))
    _snug_number(box, box.textFromValue(float(least)), box.textFromValue(float(most)))
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(round(float(least) / step), round(float(most) / step))
    slider.setValue(round(box.value() / step))

    def dragged(n: int) -> None:
        if round(box.value() / step) != n:  # a typed 0.3 stays 0.3 while the slider sits on its nearest step
            box.setValue(n * step)

    def typed(v: float) -> None:
        if slider.value() != round(v / step):
            slider.blockSignals(True)
            slider.setValue(round(v / step))
            slider.blockSignals(False)

    slider.valueChanged.connect(dragged)
    box.valueChanged.connect(typed)
    box.slider = slider  # kept alive with the box; tests reach it here
    return box, slider


def _empty_pick(box: QComboBox, words: str) -> None:
    """What a drop-down's empty pick does ("Stay on This Bloom"), in the ink of the other picks. (Petal 12-31) in a
    hint's quiet ink the whole drop-down looked switched off."""
    box.lineEdit().setPlaceholderText(words)
    # (its text box alone, bare: with the form's own padding the words sat low in the drop-down)
    box.lineEdit().setStyleSheet("QLineEdit { background: transparent; border: none; padding: 0px; min-height: 0px;"
                                 f" color: {theme.TEXT_BRIGHT}; placeholder-text-color: {theme.TEXT_BRIGHT}; }}")


def _snug_number(box: QAbstractSpinBox, *samples: str) -> QAbstractSpinBox:
    """A number box as wide as its widest likely value, the number in the middle (user 2026-12-03)."""
    from PySide6.QtGui import QFont, QFontMetrics

    bold = QFont(box.font())
    bold.setPixelSize(15)
    bold.setWeight(QFont.Weight.Bold)
    widest = max(QFontMetrics(bold).horizontalAdvance(text) for text in (*samples, "0000"))
    box.setStyleSheet(CENTRED)  # (user 2026-12-03) dead centre
    box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    box.setFixedSize(max(72, widest + 30), 36)
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return box


_STEADY_SIZES: dict[str, QSize] = {}  # a tabbed pop-up's pages size, kept for this run (it opens at it next time)


def _pill_look(picks: QWidget, pad: int) -> None:
    """(user 2026-12-06 "use the live and build style for the tabs") the header's Live | Build pill: a sunken
    strip with an edge, bold words, the picked tab in the silver "where you are" fill; `pad` each side of a word."""
    picks.setStyleSheet(
        f"#segmented {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 18px; }}"
        f"#segmented QPushButton {{ border: 1px solid transparent; border-radius: 14px; padding: 5px {pad}px;"
        f" color: {theme.SEG_TEXT}; background: transparent; font-weight: 700; }}"
        f"#segmented QPushButton:hover {{ color: {theme.TEXT}; }}"
        + theme.pick_checked("#segmented QPushButton"))


def _snug_pill(picks: QWidget, room: int) -> None:
    """A tab pill with more tabs than its column has room for at the usual spacing (Alerts' All Alerts: Sound,
    Queue, Looks, Before/After, Colors, Text, Rules needed 520 px in a 500 px column, and longer words in Spanish
    more) gets less room around each word, never cut words: the most padding that fits, down to 4 px."""
    from sprigcast.app.segmented import LIT_WEIGHT

    chips = picks.group.buttons()
    if not chips:
        return
    font = QFont(chips[0].font())
    font.setWeight(LIT_WEIGHT)
    font.setBold(True)
    words = [QFontMetrics(font).horizontalAdvance(c.text().replace("&&", "&")) + (c.iconSize().width() + 6
             if not c.icon().isNull() else 0) for c in chips]
    margins = picks.layout().contentsMargins()
    around = margins.left() + margins.right() + picks.layout().spacing() * (len(chips) - 1) + 2
    for pad in (14, 11, 8, 6, 4):
        if sum(words) + len(chips) * (2 * pad + 4) + around <= room:
            break
    if pad == 14:
        return
    _pill_look(picks, pad)
    for chip, word in zip(chips, words):
        chip.setMinimumWidth(word + 2 * pad + 4)


class _FitTabs(QTabWidget):
    """The pages with their own bar hidden (the pill above picks): as big as the page shown, not the biggest."""

    def sizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.sizeHint() if page is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.minimumSizeHint() if page is not None else super().minimumSizeHint()


def _page() -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    return page, layout


def _switch_line(box: QVBoxLayout, text: str, switch: QWidget) -> None:
    """An on/off: its name on the left, the switch at the far right."""
    row = QHBoxLayout()
    row.setSpacing(12)
    name = QLabel(text)
    name.setStyleSheet(NAME_CSS)
    name.setToolTip(switch.toolTip())
    switch.setAccessibleName(text)
    row.addWidget(name, 1)
    row.addWidget(switch)
    box.addLayout(row)


def _bold_combos(part: QWidget) -> None:
    for box in (*([part] if isinstance(part, QComboBox) else ()), *part.findChildren(QComboBox)):
        if not box.styleSheet().endswith(BOLD_COMBO):
            box.setStyleSheet(box.styleSheet() + BOLD_COMBO)


BOLD_COMBO = " QComboBox { font-size: 14px; font-weight: 700; }"
CONNECT_WORDS = ("Connect", "Sign In", "Pair", "Link")  # a card button that makes a link: green
DISCONNECT_WORDS = ("Disconnect", "Sign Out", "Unpair", "Unlink", "Forget")  # one that undoes it: red
UNLINK_COLORS = ("QPushButton:enabled { background: " + theme.pearl_fill("#d6424a") + "; color: #ffffff;"
                 " border: 1px solid #9c2229; }"
                 "QPushButton:hover { background: " + theme.pearl_fill("#e0525a") + "; }"
                 "QPushButton:pressed { background: #b02a31; }")
def _form(parent: QWidget | None = None) -> QFormLayout:
    """A names-beside-boxes form (the Web panels dialog still uses it)."""
    form = QFormLayout(parent) if parent is not None else QFormLayout()
    form.setContentsMargins(0, 0, 0, 0)
    form.setHorizontalSpacing(16)
    form.setVerticalSpacing(12)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def _name(text: str) -> QLabel:
    """A field's name beside its box in a _form, level with the middle of a one-line box."""
    label = field_label(tr(text))
    label.setStyleSheet(label.styleSheet() + " padding-top: 9px;")
    label.setMinimumHeight(BOX_HEIGHT)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    return label


NAME_CSS = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;"


def _bold(text: str) -> QLabel:
    """(user 2026-12-03 "crisp and bolder") a name: the brightest ink in Dark, the deepest in Light, big and bold."""
    label = QLabel(text)
    label.setStyleSheet(NAME_CSS)
    return label


def _platform_of(key: str) -> str:
    """The place an on/off is about ("platform_twitch", "play_twitch" and "twitch" -> "twitch"), or ""."""
    name = next((key[len(lead):] for lead in ("platform_", "play_") if key.startswith(lead)), key)
    return name if name in PLATFORM_KEYS else ""


def _platform_grid(box: QVBoxLayout, places: list) -> None:
    """(user 2026-12-03) places' on/offs two across, each with its official logo (a plug for other apps)."""
    from sprigcast.app import platform_logos

    grid = QGridLayout()
    grid.setHorizontalSpacing(22)
    grid.setVerticalSpacing(10)
    for i, (key, switch) in enumerate(places):
        place = _platform_of(key) or key
        cell = QHBoxLayout()
        cell.setSpacing(8)
        logo = QLabel()
        if platform_logos.has_logo(place):
            logo.setPixmap(platform_logos.tile(place, 20))
        else:  # other apps: a plug, so the names line up
            from sprigcast.app import icons

            logo.setPixmap(icons.icon("plug", theme.TEXT_BRIGHT, 18).pixmap(18, 18))
            logo.setFixedWidth(20)
            logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet("background: transparent;")
        cell.addWidget(logo)
        name = QLabel(_title_label(key))
        name.setStyleSheet(NAME_CSS)
        switch.setAccessibleName(name.text())
        cell.addWidget(name, 1)
        cell.addWidget(switch)
        grid.addLayout(cell, i // 2, i % 2)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    box.addLayout(grid)


def _above(text: str, widget: QWidget) -> QVBoxLayout:
    col = QVBoxLayout()
    col.setSpacing(6)
    col.addWidget(_bold(text))
    col.addWidget(widget)
    return col


def _centred(text: str, box: QWidget) -> QVBoxLayout:
    """(user 2026-12-03) a number's name centred over its box; the box centred under a longer name."""
    col = QVBoxLayout()
    col.setSpacing(6)
    name = _bold(text)
    name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    col.addWidget(name, 0, Qt.AlignmentFlag.AlignHCenter)
    col.addWidget(box, 0, Qt.AlignmentFlag.AlignHCenter)
    return col


class _Lazy(dict):
    """A dict whose missing key asks `fill(key)` to make it (a card made the first time a box of it is wanted)."""

    def __init__(self, fill, items=()):
        super().__init__(items)
        self._fill = fill

    def __missing__(self, key):
        if self._fill(key) and dict.__contains__(self, key):
            return dict.__getitem__(self, key)
        raise KeyError(key)


# Plugins that leave Ignore List accounts out (Root's PR 1381): their pop-up gets an Edit Ignore List link
IGNORE_LIST_USERS = frozenset(("alerts", "chat", "chat_walkers", "critter_catch", "emote_wall", "fan_crown",
                               "first_five", "punishments", "roll_call", "text_to_speech", "word_count"))


def uses_ignore_list(cls) -> bool:
    """A plugin that reads chat or events and skips Ignore List accounts (a class may say so with
    `uses_ignore_list = True`). Only when Tools > Chat > Chat Bot is in this build: that's where the list is kept."""
    if cls is None:
        return False
    own = getattr(cls, "uses_ignore_list", None)
    module = str(getattr(cls, "__module__", "") or "").rsplit(".", 1)[-1]
    if not (own if own is not None else module in IGNORE_LIST_USERS):
        return False
    from sprigcast.app.chat_bot_here import has_chat_bot

    return has_chat_bot()


def camera_leaves(collection) -> list:
    """The garden's camera leaves (webcams, capture cards, phone cameras are camera kind too), in garden order."""
    return [c for c in getattr(collection, "sources", None) or [] if getattr(c, "kind", "") == "camera"]


def _store_plugin(cls) -> bool:
    """A Plugin store plugin: from SprigCast's own store folder, or the copy installed in the plugins folder (loaded
    as sprigcast_plugin_<its store id>, plugins.load_plugin_file)."""
    module = str(getattr(cls, "__module__", "") or "")
    if module.startswith("sprigcast.store"):
        return True
    if not module.startswith("sprigcast_plugin_"):
        return False
    try:
        return module[len("sprigcast_plugin_"):] in _store_ids()
    except Exception:  # noqa: BLE001
        return False


_ids_made: tuple | None = None  # (the store headers they came from, the ids)


def _store_ids() -> frozenset:
    """The store's plugin ids, made once per read of the store folder. (Dew, build 6 log 2026-12-28) the window
    asks for each plugin card on the canvas, and catalog() made every plugin's requirements again each time: a
    right-click held the window 1.5 to 3 s."""
    global _ids_made
    from sprigcast import plugin_store

    if _ids_made is None or _ids_made[0] is not plugin_store._shipped or plugin_store._shipped is None:
        ids = frozenset(p.id for p in plugin_store.catalog())
        _ids_made = (plugin_store._shipped, ids)
    return _ids_made[1]


def _bloom_names(collection) -> list[str]:
    """The garden's blooms, A-Z (what a plugin's bloom picker lists)."""
    try:
        names = {s.name for s in collection.scenes if getattr(s, "kind", "show") == "show" and s.name}
    except AttributeError:  # no garden (a test)
        return []
    return sorted(names, key=str.lower)


def _is_small(widget: QWidget) -> bool:
    """A number box on its own: a few of them share a row."""
    return isinstance(widget, QAbstractSpinBox)


TIPS = {  # (mockup 54) helper words as tooltips, not lines under the form
    "text": "{time}, {time12} and {date} show a live clock. A file's text replaces Text when set.",
    "file": "A local file is used instead of the URL when set.",
    "audio_to_mixer": "The page's sound gets its own volume, mute and ducking in the Sound card. Off: it plays on "
                      "your desktop sound.",
    "keep_running": "Keeps alerts connected while another bloom is on.",
    "hide_after": "0 keeps messages up.",
    "goodbye_minutes": "Minutes before the limit that your Goodbye bloom goes on, so you can say goodbye. 0 turns "
                       "it off.",
}


BUNDLED_FAMILIES = ("Pacifico", "Pixelify Sans", "Press Start 2P")  # ship with SprigCast (style.BUNDLED_FONTS)


class FontBox(QComboBox):
    """A plugin's Font list: SprigCast's own and the short list first, then a line, then every font installed on this
    computer (system_fonts.installed), added once, the first time the list opens or the box gets focus to type in."""

    def _all_fonts(self) -> None:
        if getattr(self, "_filled", False):
            return
        self._filled = True
        from sprigcast.core import system_fonts

        shown = {str(self.itemData(i) or "").lower() for i in range(self.count())}
        rest = [f for f in (*BUNDLED_FAMILIES, *system_fonts.installed()) if f.lower() not in shown]
        if not rest:
            return
        picked, typed = self.currentIndex(), self.currentText()
        self.blockSignals(True)
        self.insertSeparator(self.count())
        for family in sorted(dict.fromkeys(rest), key=str.lower):
            self.addItem(family, family)
        self.setCurrentIndex(picked)
        if self.isEditable() and self.currentText() != typed:  # a name typed in, not one from the list
            self.setEditText(typed)
        self.blockSignals(False)

    def showPopup(self) -> None:
        self._all_fonts()
        super().showPopup()

    def focusInEvent(self, event) -> None:
        self._all_fonts()
        super().focusInEvent(event)


USUAL_H = 847  # how tall most plugins' pop-ups are (their first step beside the Preview)


class SettingsDialog(CardDialog):
    def __init__(self, title: str, defaults: dict[str, Any], settings: dict[str, Any], parent: QWidget | None = None,
                 cls: type | None = None, collection: Any = None, grab: Any = None, transitions: list | None = None):
        """A source class may also give: `ranges` {key: (least, most, step, suffix)} for a slider beside the number,
        `typed` {key: (least, most, step)} for a number typed in its box with no slider, `zero_words` {key: words}
        for what a ranged or typed number's 0 reads as ("Off"), `looks` {name: settings} for
        ready-made choices to start from, and `preview = True` for a live Preview
        card (grab: its pictures, app/source_preview.py DraftGrab; None for no preview).

        (mockup 54) The V1 layout: Settings | Style as one pill; Settings holds the leaf's own card (Timer for a
        countdown, as H : M : S) and Options (its on/offs as switches); Style holds Colors (colour pills), Text and
        Shape (Font, Text Size, Corners, Show …) and Style Rules, folded, with a reset beside it."""
        super().__init__(title, parent, width=FORM_WIDTH)
        from sprigcast.app.breathe import Breather

        self.breathe = Breather(parent)  # between its rows, so a long form doesn't hold the app still
        self._grab = grab
        self.preview_focus: str | None = None  # the open tab's made-up event (Alerts' Follow tab: "twitch:follow")
        from sprigcast.app import alert_list

        from sprigcast.app import plugin_steps as _steps

        self.listed = alert_list.wanted(cls) and _store_plugin(cls)
        # (0.8 flat, Hemlock 12-25) a store plugin's page of steps is flat too
        if self.listed or (_store_plugin(cls) and _steps.wanted(cls)):
            # (0.8 flat, Petal pc-08 set 14) one list of alerts, flat: head and foot bars, no red x
            from sprigcast.app.build_stage import KIND_TILES, PLUGIN_TILE

            tile = KIND_TILES.get(str(getattr(cls, "kind", "") or ""), PLUGIN_TILE)
            self.flat_shell(None if not self.listed else tile)
            if not self.listed:  # (user 12-27 "Preview on the Right") its line icon, On, trash and the red ×
                from types import SimpleNamespace

                from sprigcast.app.plugin_store_page import tile_of

                stem = str(getattr(cls, "__module__", "")).rsplit(".", 1)[-1].removeprefix("sprigcast_plugin_")
                _steps.frame_head(self, tile_of(SimpleNamespace(id=stem))[0])  # the same icon as its card
        else:
            self.add_close(*_mark(cls))
        self.setStyleSheet(FORM_STYLE)
        self.collection = collection
        self.kind = str(getattr(cls, "kind", "") or "")
        self._cls = cls
        self.ranges: dict[str, tuple] = dict(getattr(cls, "ranges", None) or {})
        self.looks: dict[str, dict] = dict(getattr(cls, "looks", None) or {})
        from sprigcast.app import look_tiles

        # (user 2026-12-05) looks the plugin can draw itself show as picture tiles on Style, not a list of names
        self.tile_key = (look_tiles.look_key(self.looks, defaults, dict(getattr(cls, "choices", None) or {}))
                         if callable(getattr(cls, "sample", None)) else None)
        self.look_tiles = None
        off_form = {self.tile_key, *(getattr(cls, "tile_hides", None) or ())} if self.tile_key else set()
        # (Petal's plugins12) a plugin that names the tiles' setting in a step has it there too (Audio Visualizer's Style)
        off_form -= {k for _title, keys in (getattr(cls, "steps", None) or ()) for k in keys or ()}
        # (user 2026-12-08 "have it show a drop down and you select from the list you created") a plugin's rewards are
        # picked from the ones made in Tools > Chat > Rewards: `reward_picks` {key: (platform, its reward)}; never set, the
        # one it made before shows picked. Kept out of the plugin's defaults, so only a pick here saves one.
        # (Rosemary 12-30) `settings_opened(settings)`: a setting added later, worked out from older saved ones (Chat
        # Walkers' Who Walks from its House Walkers count), so opening and saving changes nothing
        opened = getattr(cls, "settings_opened", None)
        if callable(opened) and settings is not defaults:
            try:  # (Bramble 12-30) a faulty hook never keeps a plugin's settings from opening
                got = opened(dict(settings))
            except Exception:  # noqa: BLE001
                got = None
                log.exception("settings_opened failed for %s", getattr(cls, "__name__", cls))
            if isinstance(got, dict):
                settings = got
            else:
                log.warning("settings_opened for %s gave no settings: the saved ones open",
                            getattr(cls, "__name__", cls))
        self.reward_picks = _reward_picks(cls, settings)
        from sprigcast.app import shown_places

        # (user 2026-12-30) only the signed-in platforms' settings; the others stay saved as they are
        self.places_away = shown_places.away(cls, [*defaults, *self.reward_picks]) if _store_plugin(cls) else set()
        self.reward_picks = {k: v for k, v in self.reward_picks.items() if k not in self.places_away}
        defaults = {k: v for k, v in defaults.items() if k not in self.places_away}
        if self.reward_picks:
            defaults = {**defaults, **{key: "" for key in self.reward_picks}}
            settings = {**settings, **{key: shown for key, (_place, shown) in self.reward_picks.items()}}
        self._kept = {k: v for k, v in settings.items() if k not in defaults}  # what the form doesn't show
        self.choices: dict[str, Any] = dict(getattr(cls, "choices", None) or {})
        for key, (place, _shown) in self.reward_picks.items():
            self.choices[key] = functools.partial(_reward_list, place)
        self.secrets: dict[str, str] = dict(getattr(cls, "secrets", None) or {})
        self.placeholders: dict[str, str] = dict(getattr(cls, "placeholders", None) or {})  # shown when empty
        self.longest: dict[str, int] = dict(getattr(cls, "longest", None) or {})  # letters a box takes at most
        self.labels: dict[str, str] = dict(getattr(cls, "labels", None) or {})  # a plugin's own names (in a card)
        # `long_text`: a plugin's words that run long (a chat message): the same 3-line box as Text, never cut off
        self.long_text: tuple = tuple(getattr(cls, "long_text", None) or ())
        self.short_text: tuple = tuple(getattr(cls, "short_text", None) or ())  # a word or two: one line, Text too
        self.camera_keys = set(getattr(cls, "camera_keys", None) or ())  # a garden camera leaf, saved by its id
        self.bloom_keys = set(getattr(cls, "bloom_keys", None) or ())  # bloom names: picked from the garden's
        if "every_bloom" in defaults:  # (Peony 12-27, Shows In) its list of blooms: none saved yet is none picked
            defaults = {**defaults, **{k: [] for k in self.bloom_keys if k not in defaults}}
        self.secret_fields: dict[str, QLineEdit] = {}
        secrets_after = getattr(cls, "secrets_after", None)  # the field the secrets follow (else at the end)
        hides = set(getattr(cls, "form_hides", None) or ()) - set(getattr(cls, "form_shows", None) or ())
        if _store_plugin(cls):  # (user 12-27) a plugin never sets a channel point reward's cost, it only picks one
            hides |= {k for k in defaults if k == "reward_cost" or k.endswith("_reward_cost")}
        card_plugin = "custom_look" in defaults and _store_plugin(cls)
        if card_plugin:  # (user 2026-12-04) cards have no icon now; a font file has its own row on Style
            hides |= {"show_badge", "font_file"}
        defaults = {k: v for k, v in defaults.items() if k not in hides}  # drawn from their defaults (text plugins)
        self.defaults = defaults
        self._opened_with = {k: settings.get(k, v) for k, v in defaults.items()}  # for the log line on OK
        self._saved_keys = set(settings) if settings is not defaults else set()  # (the Steps card's ✓: set before)
        self.fields: dict[str, Any] = {}
        self.look_note: QLabel | None = None
        self.tabs: QTabWidget | None = None
        self.tab_buttons: list[QPushButton] = []  # the wide pop-up's tabs at the left (_tabify)
        self.tab_frames: list[list[QWidget]] = []  # the cards on each tab, to hide a tab whose cards all hide
        # a key a plugin puts on one of its own cards stays there, even one named like a look key (Dew, build 10:
        # Text to Speech's show_card went to Style and its On Screen card stood empty)
        carded = {k for _title, keys in (getattr(cls, "cards", None) or ()) for k in keys}
        styled = [k for k in style.style_keys(defaults) if k not in self.secrets and k not in carded]
        if len(styled) < 2 or len(styled) == len(defaults):  # a colour or two alone stays on one page
            styled = []
        self.rows: dict[str, QWidget] = {}  # key -> its row, shown or hidden (`shows_when`)
        self.card_frames: dict[str, tuple[QWidget, list[str]]] = {}
        # (Dew, 0.6 build 1: Alerts still took 0.8 s to open) a store plugin's cards are made off the pop-up, in a
        # holder of their own, and only go onto a tab's page when it's first shown (_fill_page): made inside the
        # pop-up, each of Alerts' 70-odd cards was styled once there and again on its page
        self._stash: QVBoxLayout | None = None
        if _store_plugin(cls):
            stash = QWidget()
            self._stash = QVBoxLayout(stash)
            self._stash_holder = stash
        cards = tuple(getattr(cls, "cards", None) or ())
        from sprigcast.app import plugin_steps, step_cards, step_controls

        self.stepped = _store_plugin(cls) and plugin_steps.wanted(cls)
        if self.stepped:  # (user 2026-12-22, Petal's 3-step plugin pages) one page of numbered steps
            self.styled = []
            self.extras = None
            if "custom_look" in defaults:  # a card plugin: its Looks and Font File
                from sprigcast.app.card_style import StyleExtras

                self.extras = StyleExtras(self, settings)
            # the same row rules as the cards (shows_when, follows, greys_when, notes); `unshown` stays saved, unseen
            follows = getattr(cls, "follows", None)
            self.follows = dict(follows) if isinstance(follows, dict) else {}
            self.shows_when = dict(getattr(cls, "shows_when", None) or {})
            self.greys_when = dict(getattr(cls, "greys_when", None) or {})
            self.notes = dict(getattr(cls, "notes", None) or {})
            self.note_labels, self.linked_cards, self.card_link_fields = {}, {}, {}
            self._watched, self._planned = set(), {}
            for key in self.follows:
                self.choices.setdefault(key, ())
            hidden = set(off_form) | set(getattr(cls, "unshown", None) or ())
            made: dict[str, QWidget] = {}
            # (Thyme 12-27) an event list's opened pages make their boxes the first time they open (event_list)
            self.fields = _Lazy(self._build_card_of, self.fields)
            self.rows = _Lazy(self._build_card_of, self.rows)
            self._unbuilt, self._card_of_key, self._lazy_values = {}, {}, {}
            drivers = ({s for s, _ in self.follows.values()} | set(self.follows)
                       | {w for rule in self.shows_when.values() for w in settings_parts.rule_reads(rule)}
                       | {s for rules in (self.greys_when, self.notes) for sources, _ in rules.values() for s in sources})
            later = (plugin_steps.event_list.lazy_keys(cls) | plugin_steps.alerts_page.lazy_keys(cls)) - drivers - hidden
            beside = step_controls.joined_under(cls)
            # (Dew, build 12: Acorn Toss took a second to open) a grid of things makes the picked one's rows only
            self.grid_later = plugin_steps.grid_later(
                cls, [k for k in defaults if k not in hidden], {*beside, *later, *self.reward_picks})
            later |= {k for own in self.grid_later.values() for k in own}
            for key, default in defaults.items():
                if key in beside:  # on another setting's row
                    continue
                if key in later:
                    self._lazy_values[key] = settings.get(key, default)
                    continue
                self.breathe()
                widget = self._field(key, default, settings.get(key, default))
                if key in hidden:  # set by the look tiles (or kept from an older page), saved, never a row
                    widget.setParent(self)
                    widget.hide()
                    continue
                if key in TIPS:
                    (self.fields.get(key) or widget).setToolTip(tr(TIPS[key]))
                made[key] = widget
                _bold_combos(widget)  # before it has a row: styled again there, it cost a third of the boxes' time
            made.update(self._secret_rows())  # (Thyme) key boxes go where the steps put them (Text to Speech)
            made.update(self._row_buttons())  # (Aster) a name and a plain button: "Tier Board"  [Open Board]
            plugin_steps.build(self, cls, made, off_form)
            self.breathe()
            for key, (source, fill) in self.follows.items():  # (Petal) a voice list filled for the service picked
                self._refill(key, fill, self._value_of(source))
            self._filled_for = {key: self._value_of(source) for key, (source, _) in self.follows.items()}
            self._watch_drivers()
            self._show_rows()
            step_cards.follow_fills(self)
            step_cards.keep_ones(self)
            self.breathe()
        elif cards and not styled:  # a plugin with many fields: its own titled cards, not one long list
            self.styled, self.extras = styled, None
            self._carded(cls, cards, defaults, settings)
            # (Thyme 2026-12-22, Audio Visualizer's ready-made looks never showed) a carded plugin with no Style page
            # gets its looks too: drawn tiles when it can draw them, buttons otherwise, on the first tab
            if self.tile_key:
                frame, self.look_tiles = look_tiles.tiles_card(
                    self, cls, self.tile_key, settings.get(self.tile_key, defaults.get(self.tile_key)), self._use_look)
                if self._stash is not None:
                    self._stash.insertWidget(0, frame)
                else:
                    self.body.insertWidget(1, frame)
            elif self.looks:
                self._add_looks()
        else:
            self.styled = styled
            self.extras = None
            if card_plugin and styled:  # Looks, Before and After, Font File (app/card_style.py)
                from sprigcast.app.card_style import StyleExtras

                self.extras = StyleExtras(self, settings)

            groups: dict[str, list[tuple[str, QWidget]]] = {g: [] for g in ("timer", "main", "platforms", "options",
                                                                            "colors", "shape", "rules")}
            carded = bool(cards)  # (user 2026-12-05 "one long list") titled cards on Settings, the look on Style
            for key, default in defaults.items():
                if carded and key not in styled:
                    continue  # made by _carded below
                value = settings.get(key, default)
                if key == "seconds" and isinstance(default, float) and "seconds" not in settings and "minutes" in settings:
                    try:  # a countdown saved before kept minutes
                        value = float(settings["minutes"]) * 60
                    except (TypeError, ValueError):
                        value = default
                widget = self._field(key, default, value)
                if key in off_form:  # set by the look tiles, kept and saved, never a row of its own
                    widget.setParent(self)
                    widget.hide()
                    continue
                if key in TIPS:
                    (self.fields.get(key) or widget).setToolTip(tr(TIPS[key]))
                groups[self._group(key, default)].append((key, widget))
                if key == secrets_after:
                    groups["main"].extend(self._secret_rows())
            if secrets_after not in defaults:
                groups["main"].extend(self._secret_rows())

            if styled:  # (mockup 54) the pill picks the page; the tabs' own bar stays hidden
                self.page_picker = crisp_pill(Choice(((0, "Settings"), (1, "Style")), 0, pill=True))
                for chip in self.page_picker.group.buttons():
                    chip.setMinimumHeight(30)
                self.page_picker.group.idClicked.connect(self._show_page)
                self.body.addWidget(self.page_picker)
                self.tabs = _FitTabs()
                self.tabs.setObjectName("formTabs")
                self.tabs.tabBar().hide()
                page, self._settings_box = _page()
                style_page, style_box = _page()
                self.tabs.addTab(page, tt("Settings"))
                self.tabs.addTab(style_page, tt("Style"))
                self.body.addWidget(self.tabs)
            else:
                self._settings_box = style_box = self.body
            if carded:
                self._carded(cls, cards, {k: v for k, v in defaults.items() if k not in styled}, settings,
                             home=self._settings_box)
            else:
                self._build_main(self._settings_box, groups["timer"], groups["main"])
                self._build_platforms(self._settings_box, groups["platforms"])
            if styled and not carded:
                self._build_options(self._settings_box, groups["options"])
            self._build_colors(style_box, groups["colors"])
            self._build_shape(style_box, groups["shape"])
            if not styled:
                self._build_options(self._settings_box, groups["options"])
            self._build_rules(style_box, groups["rules"])
            if self.tile_key and styled:  # the plugin's own looks, drawn: no shared card looks, no clock Before/After
                frame, self.look_tiles = look_tiles.tiles_card(
                    self, cls, self.tile_key, settings.get(self.tile_key, defaults.get(self.tile_key)), self._use_look)
                style_box.insertWidget(0, frame)
            elif self.extras is not None:
                style_box.insertWidget(0, self.extras.looks_card())
                style_box.insertWidget(1, self.extras.before_after_card())
            if styled:
                self._settings_box.addStretch(1)
                style_box.addStretch(1)
                self._show_page(0, fit=False)
            if self.looks and self.look_tiles is None:
                self._add_looks()
        # (user 2026-12-09) Show and Hide: how this leaf's placements (transitions) show and hide, as its own card
        self.transitions = None
        home = getattr(self, "_settings_box", None)
        if transitions and home is not None:
            from sprigcast.app.transition_card import TransitionCard

            self.transitions = TransitionCard(transitions)
            last = home.itemAt(home.count() - 1) if home.count() else None
            at = home.count() - 1 if last is not None and last.spacerItem() is not None else home.count()
            home.insertWidget(at, self.transitions.frame)
        self.preview_home: QVBoxLayout | None = self.__dict__.get("preview_home") if self.stepped else None
        if _store_plugin(cls) and not self.stepped:  # (user 2026-12-06 "way too long make it wider and utilize tabs")
            from sprigcast.app.source_preview import wants_preview

            if self.listed:
                alert_list.build(self, cls, grab is not None and wants_preview(cls))
            else:
                self._tabify(cls, grab is not None and wants_preview(cls))
        _bold_combos(self)  # (user 2026-12-03) crisp and bolder, as the boxes
        # (Petal plugins6) the frame's one way to keep what you set: a slate Done (the red × at the top leaves it)
        # (user 12-27) the plugin pop-up's foot: Cancel (the head's × moved here) and Save, like every other pop-up
        self.ok = self.add_buttons(tr("Save"))
        if self.stepped:  # (user 12-27) Back Up, Restore and Clear Data, for a plugin that keeps data
            from sprigcast.app import plugin_data

            plugin_data.data_foot(self, cls)
        if uses_ignore_list(cls):  # (mockup "Ignore List") one shared list replaces each plugin's Hide box
            self.button_row.insertWidget(0, self._ignore_link())
        if self.stepped:
            plugin_steps.event_list.copy_foot(self, cls)
            if getattr(cls, "punishment_cards", None):
                from sprigcast.app import punishment_cards

                punishment_cards.foot(self)
        from sprigcast.app.source_preview import wants_preview

        self.breathe()
        self.breathe.stop()  # the rest starts the pop-up's own timers: made in one piece, then shown
        if grab is not None and wants_preview(cls):
            from sprigcast.app.source_preview import add_preview

            add_preview(self, grab, lambda: {**self._kept, **self.values()}, beside=True)
            if self.stepped:  # (Petal) the Preview fills its column, dark, and stays in view
                plugin_steps.fit_preview(self, grab)
                plugin_steps.place_test(self)  # (Petal plugins6) a sky Test under it, its play menu
                from sprigcast.app import big_preview

                big_preview.add_expand(self)  # (Petal, row 38) its expand mark: the Larger Preview
        if self.listed:
            alert_list.finish(self)
        if self.stepped and getattr(self, "preview", None) is None:
            plugin_steps.no_preview(self)  # (Lichen, 0.7-3) no Preview here: no empty column where it would be
        text = self.fields.get("text")
        # a text source: type straight away. (Petal 12-31) not a plugin's words, selected on a step nobody opened yet
        if isinstance(text, (QLineEdit, QPlainTextEdit)) and not self.stepped:
            text.selectAll()
            text.setFocus()
        for least, most in getattr(cls, "least_most", ()):  # (Dew, build 18) a shortest over its longest was accepted
            self._keep_in_order(least, most)
        # (Dew, PC 0.7-3) what the form shows as it opens: Save says (and writes) only what was really changed
        self._shown_values = self.values()
        if getattr(self, "alerts_page", None) is not None:
            self.alerts_page.ready()
        if getattr(self, "step_lines", None):  # the Steps card's ✓ now there's a "before" to compare with
            from sprigcast.app import plugin_steps as steps_page

            steps_page._mark_step(self, 0)

    def _keep_in_order(self, least: str, most: str) -> None:
        """Two numbers where one can't pass the other (`least_most`): the one left alone follows the one typed, once
        its box is left."""
        low, high = self.fields.get(least), self.fields.get(most)
        if not isinstance(low, QAbstractSpinBox) or not isinstance(high, QAbstractSpinBox):
            return
        low.editingFinished.connect(lambda: low.value() > high.value() and high.setValue(low.value()))
        high.editingFinished.connect(lambda: low.value() > high.value() and low.setValue(high.value()))

    def to_save(self, before: dict[str, Any]) -> dict[str, Any]:
        """The leaf's settings after Save: what it had, with every box the person changed, and the boxes it already
        had a value for. A box left untouched that the leaf never had stays out (it runs on its default, as it
        did), so a Save no longer writes hundreds of defaults into the garden (Alerts wrote 762)."""
        shown = getattr(self, "_shown_values", None)
        now = self.values()
        if shown is None:
            return {**before, **now}
        return {**before, **{k: v for k, v in now.items() if k in before or v != shown.get(k)}}

    def _ignore_link(self) -> QPushButton:
        """Edit Ignore List, at the left of Save: Chat Bot's tile and plain words, opening Tools > Chat > Chat Bot on its
        Ignore List tab (a link, so no button colour of its own)."""
        from sprigcast.app import icons

        link = QPushButton(tt("Edit Ignore List"))
        link.setObjectName("ignoreLink")
        link.setIcon(icons.press_tile_icon("chat", theme.TOOL_TILES["chat"], 22))
        link.setIconSize(QSize(22, 22))
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.setAutoDefault(False)  # Enter means Save
        link.setToolTip(tr("Accounts on the Ignore List (Tools › Chat › Chat Bot) are left out here"))
        link.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 10px;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; padding: 4px 8px; min-height: 0; text-align: left; }}"
            f"QPushButton:hover {{ text-decoration: underline; background: {theme.CHROME}; }}"
            f"QPushButton:focus {{ border-color: {theme.ACCENT}; }}")
        link.clicked.connect(self.open_ignore_list)
        if getattr(self, "stepped", False):  # (Petal 12-27, simple line icons) a plain raised button, a line icon
            from sprigcast.app.menu_look import line_icon

            link.setIcon(line_icon("chat", 16, theme.TEXT_BRIGHT))
            link.setIconSize(QSize(16, 16))
            link.setStyleSheet(theme.button_style(14, "6px 14px"))
        self.ignore_link = link
        return link

    def open_ignore_list(self) -> None:
        from sprigcast.app.chat_window import open_chat

        open_chat(self, "ignore", "ignore")  # (0.8) the one Chat window's Ignore & Unfollows

    def preview_across(self, frame, view, shape: tuple[int, int]) -> None:
        """(Dew, 0.6 build 1: small words tiny in the Preview) a wide card's Preview across the top of the pop-up,
        the tabs under it at full width, when the screen has the height; else it stays in the left column."""
        from sprigcast.app.card import screen_room

        body, row, holder, stack = self._tab_parts
        room = screen_room(self.parentWidget() or self)
        across = TAB_LEFT + 16 + TAB_RIGHT - 34  # the card's inside
        w, h = shape
        tall = max(80, min(214, round(across * h / w) + 6))
        if room is not None and room.height() < 860:  # a short screen: no room for both one above the other
            self.preview_home.insertWidget(0, frame)
            return
        view.setFixedHeight(tall)
        body.insertWidget(body.indexOf(row), frame)
        holder.hide()
        stack.setFixedWidth(TAB_LEFT + 16 + TAB_RIGHT)

    # Where each field goes ---------------------------------------------------------------------------------------

    def _group(self, key: str, default: Any) -> str:
        if key == "custom_look":
            return "rules"
        if isinstance(self.fields.get(key), TimeBoxes):
            return "timer"
        if isinstance(default, bool):
            if key in self.styled:
                return "shape"
            return "platforms" if key in PLATFORM_CARD and any(k in self.defaults for k in PLATFORM_KEYS) else "options"
        if key.endswith("color") and key not in self.choices:
            return "colors"
        return "shape" if key in self.styled else "main"

    def _build_main(self, home: QVBoxLayout, timer: list, rows: list) -> None:
        if not timer and not rows:
            return
        frame, box = card_section(tt("Timer") if timer else tt("Settings"), 10)
        for _key, widget in timer:
            box.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        self._fill(box, rows)
        home.addWidget(frame)

    def _fill(self, box: QVBoxLayout, rows: list) -> None:
        """Names above their boxes; a few number boxes in a row share one line."""
        i = 0
        while i < len(rows):
            key, widget = rows[i]
            if _is_small(widget):
                line = QHBoxLayout()
                line.setSpacing(18)
                while i < len(rows) and _is_small(rows[i][1]) and line.count() < 3:
                    line.addLayout(_centred(_title_label(rows[i][0]), rows[i][1]))
                    i += 1
                line.addStretch(1)
                box.addLayout(line)
                continue
            box.addLayout(_above(_title_label(key), widget))
            i += 1

    def _build_platforms(self, home: QVBoxLayout, rows: list) -> None:
        """(user 2026-12-03 "not just one long list") the places on a card of their own, two across, each with its
        official logo; a switch about all of them (Each Platform) on top."""
        if not rows:
            return
        frame, box = card_section(tt("Platforms"), 10)
        for key, switch in rows:
            if key not in PLATFORM_KEYS:
                _switch_line(box, _title_label(key), switch)
        _platform_grid(box, [(k, w) for k, w in rows if k in PLATFORM_KEYS])
        home.addWidget(frame)

    def _build_options(self, home: QVBoxLayout, rows: list) -> None:
        if not rows:
            return
        frame, box = card_section(tt("Options"), 10)
        for key, switch in rows:
            _switch_line(box, _title_label(key), switch)
        home.addWidget(frame)

    def _build_colors(self, home: QVBoxLayout, rows: list) -> None:
        if not rows:
            return
        frame, box = card_section(tt("Colors"), 10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        # three across when they fit whole, else two (V1 shot 2026-12-05: three pills need 416 px, the card has
        # about 360, so Accent's code ran off the pop-up's edge)
        room = FORM_WIDTH - 44 - 36  # the pop-up less the body's and the card's sides
        widest = max((w.minimumSizeHint().width() for _k, w in rows), default=0)
        across = 3 if 3 * widest + 2 * 10 <= room else 2
        for i, (key, widget) in enumerate(rows):
            line, col = divmod(i, across)
            grid.addWidget(_bold(_color_name(key)), line * 2, col)
            grid.addWidget(widget, line * 2 + 1, col)
        for col in range(across):
            grid.setColumnStretch(col, 1)
        box.addLayout(grid)
        home.addWidget(frame)

    def _build_shape(self, home: QVBoxLayout, rows: list) -> None:
        if not rows:
            return
        frame, box = card_section(tt("Text and Shape"), 10)
        by_key = dict(rows)
        if "font" in by_key:
            box.addLayout(_above(_title_label("font"), by_key["font"]))
        if self.extras is not None:
            box.addLayout(self.extras.font_file_row())
        pair = [k for k in ("text_scale", "corners") if k in by_key]
        if pair:
            line = QHBoxLayout()
            line.setSpacing(14)
            for k in pair:
                column = _above(_title_label(k), by_key[k])
                column.addStretch(1)  # the names level with each other, whatever the box's height
                line.addLayout(column, 1 if k == "corners" else 0)
            if "corners" not in pair:
                line.addStretch(1)
            box.addLayout(line)
        rest = [(k, w) for k, w in rows if k not in ("font", "text_scale", "corners")]
        self._fill(box, [(k, w) for k, w in rest if not isinstance(self.defaults.get(k), bool)])
        for k, w in rest:
            if isinstance(self.defaults.get(k), bool):
                _switch_line(box, _title_label(k), w)
        home.addWidget(frame)

    def _build_rules(self, home: QVBoxLayout, rows: list) -> None:
        """Style Rules, folded, with the style's reset beside it (mockup 54)."""
        if not rows:
            return
        from sprigcast.app import icons

        edit = rows[0][1]
        frame, box = card_section("", 10)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(section_title(tt("Style Rules")))
        head.addStretch(1)
        if self.styled:
            reset = QPushButton()
            reset.setIcon(icons.icon("reload", theme.TEXT_BRIGHT, 16))
            reset.setIconSize(QSize(16, 16))
            reset.setFixedSize(30, 30)
            reset.setToolTip(tt("Reset Style"))
            reset.setAccessibleName(tt("Reset Style"))
            reset.setAutoDefault(False)  # Enter never resets the style: it means Save
            reset.setCursor(Qt.CursorShape.PointingHandCursor)
            reset.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
                                " border-radius: 14px; min-height: 28px; max-height: 28px; min-width: 28px;"
                                " max-width: 28px; padding: 0; }"
                                f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; border-color: {theme.ACCENT}; }}")
            reset.clicked.connect(lambda: self._reset_style(self.styled))
            head.addWidget(reset)
            self.reset = reset
        self.fold = QPushButton()
        self.fold.setFixedSize(30, 30)
        self.fold.setIconSize(QSize(16, 16))
        self.fold.setAutoDefault(False)
        self.fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 0; padding: 0; }")
        self.fold.clicked.connect(lambda: self._show_rules(not edit.isVisible()))
        head.addWidget(self.fold)
        box.addLayout(head)
        box.addWidget(edit)
        self.look_note = QLabel()
        self.look_note.setWordWrap(True)
        self.look_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        box.addWidget(self.look_note)
        home.addWidget(frame)
        edit.textChanged.connect(self._check_look)
        self._show_rules(bool(edit.toPlainText().strip()))
        self._check_look()

    def _show_rules(self, shown: bool) -> None:
        from sprigcast.app import icons

        edit = self.fields["custom_look"]
        edit.setVisible(shown)
        if self.look_note is not None:
            self.look_note.setVisible(shown and bool(self.look_note.text()))
        self.fold.setIcon(icons.icon("chevron-up" if shown else "chevron-down", theme.TEXT_BRIGHT, 16))
        self.fold.setToolTip(tt("Hide") if shown else tt("Show"))
        if self.isVisible():
            QTimer.singleShot(0, self, self.adjustSize)

    def _show_page(self, index: int, fit: bool = True) -> None:
        if self.tabs is None:
            return
        if self.tab_buttons:  # the wide, tabbed plugin pop-up: the list at the left picks
            self._pick_tab(index)
            return
        for i in range(self.tabs.count()):  # the dialog fits the page shown, not the taller one
            self.tabs.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
                                              if i == index else QSizePolicy.Policy.Ignored)
        self.tabs.setCurrentIndex(index)
        self.page_picker.set_value(index)
        self.tabs.updateGeometry()
        if fit and self.isVisible():
            QTimer.singleShot(0, self, self.adjustSize)

    def _add_looks(self) -> None:
        """Ready-made choices on a card of their own, above the settings: a click fills the form in."""
        frame, box = card_section(tt("Looks"), 10)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.look_buttons: dict[str, QPushButton] = {}
        for i, (name, values) in enumerate(self.looks.items()):
            button = QPushButton(tt(name))
            button.setStyleSheet(theme.button_style(15, "6px 10px") + "QPushButton { font-weight: 700; }")
            button.setAutoDefault(False)  # Enter means Save
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, v=values: self._use_look(v))
            self.look_buttons[name] = button
            grid.addWidget(button, i // LOOKS_ACROSS, i % LOOKS_ACROSS)  # even columns: never wider than the card
        box.addLayout(grid)
        if self.tabs is not None:
            self._settings_box.insertWidget(0, frame)
        else:
            self.body.insertWidget(1, frame)  # under the heading

    def _use_look(self, values: dict) -> None:
        for key, value in values.items():
            if key in self.fields:
                self._set(key, value)
        if self.look_tiles is not None and self.tile_key in values:
            self.look_tiles.pick(values[self.tile_key])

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
        if self.extras is not None:
            self.extras.reset()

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
        elif isinstance(widget, (QSpinBox, QDoubleSpinBox, TimeBoxes)):
            widget.setValue(value)
        elif isinstance(widget, Choice):
            widget.set_value(value)
        elif isinstance(widget, QPlainTextEdit):
            widget.setPlainText(str(value))
        else:
            widget.setText(str(value))

    # The wide plugin pop-up (user 2026-12-06 "the plugins popup are way too long make it wider and utilize tabs",
    # "for alerts you have twitch youtube and kick tabs and those have sub tabs", "do the same for others instead
    # of having each on one page also show the preview box"): the Preview and a list of tabs on the left, one tab's
    # cards on the right. A plugin's `tabs` ((tab, (card title, ...)), ...) groups cards: a tab of several shows
    # them as sub-tabs in a pill along its top. Cards not named there get a tab each; the look is the Style tab.

    def _section_frames(self, box: QVBoxLayout) -> list[QWidget]:
        out = []
        for i in range(box.count()):
            widget = box.itemAt(i).widget()
            if widget is not None and widget is not getattr(self, "page_picker", None) and widget is not self.tabs:
                out.append(widget)
        return out

    def _card_title(self, frame: QWidget) -> str:
        for title, (known, _keys) in self.card_frames.items():
            if known is frame:
                return title
        label = frame.findChild(QLabel, "sectionTitle")
        return label.text() if label is not None else tt("Settings")

    def _tabify(self, cls: type, previewed: bool) -> None:
        body = self.body
        style_page = None
        if self.tabs is not None:  # Settings | Style: the cards come off the Settings page
            frames = self._section_frames(self._settings_box)
            style_page = self.tabs.widget(1)
        else:
            frames = [body.itemAt(i).widget() for i in range(1, body.count()) if body.itemAt(i).widget() is not None]
        if self._stash is not None:  # the cards made off the pop-up come first, as they were made first
            frames = self._section_frames(self._stash) + frames
        named = [(self._card_title(f), f) for f in frames]
        looks = [(self._card_title(f), f) for f in self._section_frames(style_page.layout())] if style_page else []
        for _t, frame in looks:
            frame.setVisible(True)  # off the old pill's hidden page
        by_title = {**dict(looks), **dict(named)}  # a plugin's `tabs` may place Style's cards too (All Alerts)
        placed: set[str] = set()

        def resolve(entry) -> tuple[str, Any] | None:
            """A `tabs` entry: a card's title, or (tab, (entries...)) for a tab with sub-tabs."""
            if isinstance(entry, str):
                # a plugin's own card goes by its English title; SprigCast's own Style cards (Colors, Looks...) by
                # the words they show, so in another language "Colors" finds "Colores" (Alerts' All Alerts tab)
                entry = entry if entry in by_title else tt(entry)
                if entry not in by_title:
                    return None
                placed.add(entry)
                return entry, by_title[entry]
            name, members = entry
            kids = [k for k in (resolve(m) for m in members) if k is not None]
            if not kids:
                return None
            return (name, kids[0][1]) if len(kids) == 1 and not isinstance(kids[0][1], list) else (name, kids)

        groups: list[tuple[str, Any]] = [g for g in (resolve(e) for e in (getattr(cls, "tabs", None) or ())) if g]
        rest = [(t, f) for t, f in named if t not in placed]
        for title, frame in rest:  # the rest in their own order, a tab each (a Looks card heads the first)
            if title == tt("Looks") and groups:
                first_name, first = groups[0]
                groups[0] = (first_name, [(title, frame), *(first if isinstance(first, list) else [(first_name, first)])])
                continue
            groups.append((title, frame))
        looks = [(t, f) for t, f in looks if t not in placed]
        # (user 2026-12-06 "organize the other plugins too") a plugin's own look cards (Clip Title's Colors and
        # Style Rules) join one Style tab at the end, as every plugin's look does
        style_titles = {w for t in ("Colors", "Text and Shape", "Style Rules", "Before and After") for w in (t, tt(t))}
        looks += [(n, node) for n, node in groups if n in style_titles and not isinstance(node, list)]
        groups = [(n, node) for n, node in groups if not (n in style_titles and not isinstance(node, list))]
        if looks:  # Style's cards as its sub-tabs (Looks, Colors, Text and Shape, Style Rules)
            if looks:
                groups.append((tt("Style"), looks if len(looks) > 1 else looks[0][1]))
        if not groups:
            return
        # short names so Style's sub-tabs fit one pill beside the Preview
        self._sub_names = {tt("Before and After"): tt("Before/After"), tt("Text and Shape"): tt("Text"),
                           tt("Style Rules"): tt("Rules"), **dict(getattr(cls, "tab_names", None) or {})}

        stack = self._pages([(n, node) for n, node in groups])
        self.tab_frames = [self._frames_in(node) for _n, node in groups]
        for widget in (getattr(self, "page_picker", None), self.tabs):
            if widget is not None:
                body.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
        self.tabs = stack

        if stack.count() > 1:  # (user 2026-12-06 "just tab at the top") the tabs in one pill across the top
            self.top_picks = self._picks([n for n, _ in groups], stack, logos=True)
            self.tab_buttons = list(self.top_picks.group.buttons())
            body.addWidget(self.top_picks)
        left = QVBoxLayout()
        left.setSpacing(14)
        self.preview_home = left
        left.addStretch(1)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setFixedWidth(TAB_LEFT)
        holder.setLayout(left)
        row = QHBoxLayout()
        row.setSpacing(16)
        if previewed:
            row.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)
            stack.setFixedWidth(TAB_RIGHT)
        else:  # nothing to preview: the tabs use the whole width
            holder.hide()
            stack.setFixedWidth(TAB_LEFT + 16 + TAB_RIGHT)
        row.addWidget(stack, 1, Qt.AlignmentFlag.AlignTop)
        body.addLayout(row)
        self._tab_parts = (body, row, holder, stack)
        self._card.setFixedWidth(TAB_LEFT + 16 + TAB_RIGHT + 48)
        if getattr(cls, "place_tabs", False):
            self._registered_only([n for n, _ in groups])
        self._pick_tab(0)
        self._sync_tabs()

    def _frames_in(self, node) -> list[QWidget]:
        if isinstance(node, list):
            return [f for _n, kid in node for f in self._frames_in(kid)]
        return [node]

    def _pages(self, members: list[tuple[str, Any]]) -> QTabWidget:
        """A tab's pages (bar hidden): a card each, or a page of sub-tabs with their own pill along its top."""
        pages = _FitTabs()
        pages.setObjectName("formTabs")
        pages.tabBar().hide()
        pages.setStyleSheet("QTabWidget#formTabs::pane { border: none; background: transparent; }")
        # (Dew, V1 build 11 on the PC: Alerts' pop-up held the app 1.4 s as it opened) a tab's cards go onto its
        # page the first time it's shown: moving every card of 22 tabs into its page up front was most of the open
        # (each move restyles the whole card). Until then a card is parked: out of the layout, hidden.
        if not hasattr(self, "_waiting_pages"):
            self._waiting_pages: dict[int, tuple[QVBoxLayout, Any]] = {}
            self._parked: dict[QWidget, bool] = {}  # a parked card: whether it should show once it's put in
        for name, node in members:
            page, box = _page()
            for frame in self._frames_in(node):
                self._park(frame)
            pages.addTab(page, name)
            self._waiting_pages[id(page)] = (box, node)
        self._fit_page(pages, 0)
        return pages

    def _park(self, frame: QWidget) -> None:
        if frame in self._parked:
            return
        self._parked[frame] = not frame.isHidden()
        layout = frame.parentWidget().layout() if frame.parentWidget() is not None else None
        if layout is not None:
            layout.removeWidget(frame)
        frame.hide()

    def _fill_page(self, page: QWidget) -> None:
        """A tab's page gets its cards (or its sub-tabs) the first time it's shown."""
        waiting = getattr(self, "_waiting_pages", {}).pop(id(page), None)
        if waiting is None:
            return
        box, node = waiting
        if isinstance(node, list):
            inner = self._pages(node)
            box.addWidget(self._picks([self._sub_names.get(n, n) for n, _ in node], inner))
            box.addWidget(inner)
        else:
            title = next((t for t, (f, _k) in self.card_frames.items() if f is node), None)
            made = title is not None and title in getattr(self, "_unbuilt", {})
            if made:
                self._build_card(title)
            box.addWidget(node)
            node.setVisible(self._parked.pop(node, True))
            if made:
                self._show_rows()  # its rows' own shown-or-not, now that they're made
        box.addStretch(1)

    def _frame_shown(self, frame: QWidget) -> bool:
        parked = getattr(self, "_parked", {})
        return parked[frame] if frame in parked else not frame.isHidden()

    def _picks(self, names: list[str], pages: QTabWidget, logos: bool = False) -> QWidget:
        picks = Choice(tuple(enumerate(names)), 0, pill=True)
        picks.setProperty("tabPill", True)
        _pill_look(picks, 14)
        picks.layout().setContentsMargins(4, 4, 4, 4)
        from sprigcast.app.segmented import room_for_bold
        from sprigcast.app import platform_logos

        for chip in picks.group.buttons():
            chip.setMinimumHeight(30)
            room_for_bold(chip)
            place = chip.text().lower()
            if logos and platform_logos.has_logo(place):  # the places' tabs carry their logos
                chip.setIcon(QIcon(platform_logos.tile(place, 18)))
                chip.setIconSize(QSize(18, 18))
        picks.group.idClicked.connect(lambda i, t=pages: self._pick_tab(i) if t is self.tabs else self._fit_page(t, i))
        return picks

    def _registered_only(self, names: list[str]) -> None:
        """(user 2026-12-06 "with the one that are registered") only the places you're signed in to get a tab;
        signed in nowhere yet, all of them show, so you can set them up before connecting."""
        from sprigcast.app import shown_places

        try:
            gone = shown_places.hidden()  # (TikTok with TikFinity connected; never on a Mac or Linux)
        except Exception:  # noqa: BLE001
            gone = set()
        self.unregistered = {n for n in names if n.lower() in gone}

    def _pick_tab(self, index: int) -> None:
        if self.tabs is None or not 0 <= index < self.tabs.count():
            return
        self._fit_page(self.tabs, index)
        if self.tab_buttons:
            self.tab_buttons[index].setChecked(True)

    def _fit_page(self, pages: QTabWidget, index: int) -> None:
        """The pop-up as tall as the tab shown, not the tallest one (Captions' Style Rules left a gap on Listening)."""
        self._fill_page(pages.widget(index))
        for i in range(pages.count()):
            pages.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
                                          if i == index else QSizePolicy.Policy.Ignored)
        pages.setCurrentIndex(index)
        pages.updateGeometry()
        if self.isVisible():
            QTimer.singleShot(0, self, self._fit_in_place)
            QTimer.singleShot(40, self, self._no_squeeze)  # once the pick's layout pass is done
        self._focus_preview()

    def name_fields(self) -> int:
        """(Dew, build 17 PC: "3 controls have no name for screen readers: CountBox x3", Clip Player; Petal 01-02: text
        boxes, drop-downs and colors in nine plugins) every box with no name of its own takes its setting's name, as on
        its row. Returns how many were named."""
        named = 0
        for key, field in getattr(self, "fields", {}).items():
            if not isinstance(field, QWidget):
                continue
            name = self._name(key) or _title_label(key)  # (a card whose heading names it has "" as its row's name)
            if not field.accessibleName():
                field.setAccessibleName(name)
                named += 1
            pill = field.parentWidget()
            if pill is not None and pill.objectName() == "colorPill":  # (the box that shows is the code beside it)
                code = pill.findChild(QLineEdit, "colorCode")
                if code is not None:
                    code.setAccessibleName(name)
        return named

    def showEvent(self, event) -> None:  # noqa: N802
        self.name_fields()  # (before modal's check, a turn after it shows)
        super().showEvent(event)
        self._align_sliders()
        QTimer.singleShot(0, self, self._align_sliders)  # once the boxes are polished too
        if not getattr(self, "_room_made", False):
            self._room_made = True
            if getattr(getattr(self, "_cls", None), "tab_samples", None):
                self._focus_preview()  # the first step's own sample from the start (Tier Vote's close-ups)
            self._one_top()
            self._room_for_tallest_tab()
            if self.tabs is not None and self.tabs.count() > 1:  # then one steady size for every tab
                self._steady_queue = list(range(self.tabs.count()))
                QTimer.singleShot(0, self, self._steady_step)

    def _one_top(self) -> None:
        """(Dew, build 12: each plugin's pop-up opened at a height of its own, so its Steps list was somewhere else
        every time) every plugin's pop-up has its top at one place: where one of the usual height is centred."""
        if not getattr(self, "stepped", False):
            return
        from sprigcast.app.card import keep_on_screen, screen_room

        room = screen_room(self)
        if room is None or room.isEmpty():
            return
        usual = min(USUAL_H, round(room.height() * 0.92))
        top = room.top() + max(0, room.height() - usual) // 2
        # (Dew, build 13: Acorn Toss, 1012 px tall, was centred as it was and opened 45 px higher than the others,
        # over the top bar) a taller one keeps the same top and stops at the screen's foot: its middle scrolls
        self.kept_top = top
        if self.height() > room.bottom() + 1 - top:
            from sprigcast.app.card import FitScroll

            for body in self.findChildren(FitScroll):
                body._needed = None
                body._refit()
            self.adjustSize()
        self.move(self.x(), top)
        keep_on_screen(self)

    def _align_sliders(self) -> None:
        """(Dew's sweep 48) every slider's number box as wide as the widest one: one straight column."""
        import shiboken6

        boxes = [b for b in getattr(self, "_slider_boxes", []) if shiboken6.isValid(b)]
        if boxes:
            widest = max(b.width() for b in boxes)
            for b in boxes:
                if b.width() != widest:
                    b.setFixedWidth(widest)
        for group in getattr(self, "_small_groups", []):
            pairs = [(b, m) for b, m in group if shiboken6.isValid(b)]
            if len(pairs) < 2:
                continue
            widest = max(max(b.width(), b.sizeHint().width()) for b, _ in pairs)
            marks = [m for _, m in pairs if m is not None and shiboken6.isValid(m)]
            spot = max((m.sizeHint().width() for m in marks), default=0)
            for b, _ in pairs:
                if b.width() != widest:
                    b.setFixedWidth(widest)
            for m in marks:
                m.setFixedWidth(spot)

    def _steady_step(self) -> None:
        """(Lichen, 0.6 test build 2: Live Captions' pop-up still changed size and moved with each tab) right after
        it opens, each tab's cards are made, one tab per turn of the event loop so the pop-up stays quick to answer;
        then the pop-up takes the size of its biggest tab once and keeps it."""
        queue = getattr(self, "_steady_queue", [])
        if self.tabs is None or not queue or not self.isVisible():
            return
        item = queue.pop(0)
        if isinstance(item, QWidget):  # a sub-tab's page: only its own cards, as before
            self._fill_page(item)
        else:
            page = self.tabs.widget(item)
            self._fill_page(page)
            # sub-tabs (Alerts' places) get theirs too, each on a turn of its own (Dew, 0.7 build 1: Alerts held
            # 0.45 s while opening when all its places were made in one go)
            waiting = getattr(self, "_waiting_pages", {})
            queue[:0] = [inner.widget(j) for inner in page.findChildren(_FitTabs) for j in range(inner.count())
                         if id(inner.widget(j)) in waiting]
        if queue:
            QTimer.singleShot(0, self, self._steady_step)
        else:
            self._steady_size()
            QTimer.singleShot(0, self, self._align_sliders)  # every tab's boxes are made now

    def _steady_size(self) -> None:
        from sprigcast.app.card import screen_room

        if self.tabs is not None:  # tab pills inside the tabs fit the tabs' width: tighter, never past the edge
            for pill in self.tabs.findChildren(Choice):
                if pill.property("tabPill"):
                    _snug_pill(pill, self.tabs.maximumWidth())

        if self.tabs is None:  # (a list, not tabs: app/alert_list.py keeps one size itself)
            return
        tabs, shown = self.tabs, self.tabs.currentIndex()
        top_left = self.pos()
        self.setUpdatesEnabled(False)  # each tab is laid out once, unseen, to learn the size it needs
        try:
            widest = tallest = 0
            for i in list(range(tabs.count())) + [shown]:
                for k in range(tabs.count()):
                    tabs.widget(k).setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
                                                 if k == i else QSizePolicy.Policy.Ignored)
                tabs.setCurrentIndex(i)
                tabs.updateGeometry()
                if self.layout() is not None:
                    self.layout().activate()
                hint = tabs.sizeHint()
                widest, tallest = max(widest, hint.width()), max(tallest, hint.height())
            room = screen_room(self)
            self._steady = QSize(widest, tallest).expandedTo(_STEADY_SIZES.get(self._steady_key(), QSize()))
            self._steady = self._steady.boundedTo(tabs.maximumSize())  # the width the tabs were made, at most
            tabs.setMinimumSize(self._steady)
            self.adjustSize()
            over = self.frameGeometry().height() - room.height() if room is not None else 0
            if over > 0:  # never taller than the screen
                self._steady.setHeight(max(0, self._steady.height() - over))
                tabs.setMinimumSize(self._steady)
                self.adjustSize()
            _STEADY_SIZES[self._steady_key()] = self._steady
            self._no_squeeze()
            if room is not None and self.frameGeometry().bottom() > room.bottom():  # moved up once, now, if need be
                top_left.setY(max(room.top(), top_left.y() - (self.frameGeometry().bottom() - room.bottom())))
            self.move(top_left)
        finally:
            self.setUpdatesEnabled(True)
        from sprigcast.app.card import keep_on_screen

        keep_on_screen(self)

    def _room_for_tallest_tab(self) -> None:
        """Placed once, as it opens, so its tallest tab fits on the screen below its top: a taller tab then grows
        the pop-up downward and it never moves (Lichen, Ubuntu V1 build 11: Live Captions' Style tab, 693 px at
        1280x800, pushed the pop-up up the screen and the tabs slid from under the pointer)."""
        if self.tabs is None or self.tabs.count() < 2:
            return
        from sprigcast.app.card import screen_room

        room = screen_room(self)
        page = self.tabs.currentWidget()
        if room is None or page is None:
            return
        tallest = max(self.tabs.widget(i).sizeHint().height() for i in range(self.tabs.count()))
        grows = max(0, tallest - page.sizeHint().height())
        over = self.frameGeometry().bottom() + grows - room.bottom()
        if over > 0:
            self.move(self.x(), max(room.top(), self.y() - over))

    def _fit_in_place(self) -> None:
        """As tall as the tab now shown, its top where it was: the tabs stay under the pointer (Lichen, Ubuntu:
        Live Captions' pop-up moved with each tab, so the tabs slid away from the mouse)."""
        top_left = self.pos()
        self._no_squeeze()
        self.adjustSize()
        self.move(top_left)
        from sprigcast.app.card import keep_on_screen

        keep_on_screen(self)  # only if the taller tab would run off the screen
        if self.tabs is not None and getattr(self, "_steady", None) is not None:  # grown: it stays this big now
            self._steady = self._steady.expandedTo(self.tabs.size()).expandedTo(self.tabs.sizeHint())
            # never wider than the tabs were made: a wide page's hint (Alerts' Style, 520) ran the column 20 px past
            # the card's right edge and cut its last chip off (Poppy, 2026-12-09)
            self._steady = self._steady.boundedTo(self.tabs.maximumSize())
            self.tabs.setMinimumSize(self._steady)
            _STEADY_SIZES[self._steady_key()] = self._steady
            self._no_squeeze()

    def _no_squeeze(self) -> None:
        """(Lichen, 0.7 build 1 at 1280x800: Alerts' Text tab had its boxes' bottoms cut off) the tabs are never
        held below what the tab shown needs: on a short screen the pop-up's body scrolls instead of squeezing it."""
        page = self.tabs.currentWidget() if self.tabs is not None else None
        if page is None:
            return
        # the open sub-tabs' pages, deepest first, measured as they are now (a pick's layout pass may still wait)
        for pages in reversed([page] + page.findChildren(_FitTabs)):
            shown = pages.currentWidget() if isinstance(pages, QTabWidget) else pages
            if shown is not None and shown.isVisible() and shown.layout() is not None:
                shown.layout().invalidate()
                shown.layout().activate()
        need = page.minimumSizeHint().height()
        if self.tabs.minimumHeight() < need:
            self.tabs.setMinimumHeight(need)
            if self.layout() is not None:
                self.layout().activate()

    def _steady_key(self) -> str:
        return f"{getattr(self._cls, '__name__', '')}:{self.windowTitle()}"

    def _tab_path(self) -> list[str]:
        """The open tabs' names, top first (["YouTube", "Super Chat", "Alert"])."""
        if getattr(self, "_list_path", None) is not None:  # the list's picked alert (app/alert_list.py)
            return list(self._list_path)
        path, pages = [], self.tabs
        if pages is None and getattr(self, "step_pill", None) is not None:  # a long step page's tabs (Thyme)
            at = self.step_pill.value()  # (More, its own page at the end, isn't a named tab)
            return [self.step_tab_titles[at]] if 0 <= at < len(self.step_tab_titles) else ["More"]
        while isinstance(pages, QTabWidget) and pages.count():
            index = pages.currentIndex()
            path.append(pages.tabText(index))
            page = pages.widget(index)
            pages = page.findChild(QTabWidget, "formTabs", Qt.FindChildOption.FindDirectChildrenOnly) \
                if page is not None else None  # its sub-tabs sit right on the page (_pages)
        return path

    def _focus_preview(self) -> None:
        """(Dew, V1 build 9: Alerts' Follow tab previewed a 6-month resub) the Preview shows the open tab's own
        made-up event: a place's tab, then one of its alerts, picks the simulation with that place and name."""
        if getattr(self, "_grab", None) is None and not _store_plugin(self._cls):
            return
        if getattr(self, "alerts_page", None) is not None:  # (Alerts) the page knows which alert is open
            self.alerts_page.focus()
            return
        path = self._tab_path()
        focus = None
        # (Dew, V1 build 10: Punishments showed "10 Pushups" on Screen Effects) a plugin may name a sample per tab:
        # `tab_samples = {"Screen Effects": "tab:effects"}`, handed to sample(simulation=...); the deepest open tab wins
        tab_samples = dict(getattr(self._cls, "tab_samples", None) or {})
        parts = getattr(self, "step_parent", None) or {}  # "Ending, Part 2" previews as "Ending" (plugin_steps)
        for name in reversed(path):
            name = parts.get(name, name)
            if name in tab_samples:
                focus = tab_samples[name]
                break
        sims_of = getattr(self._cls, "simulations", None)
        if focus is None and callable(sims_of) and len(path) >= 2:
            place, name = path[0].lower(), path[1]
            try:
                sims = [sim for sim in sims_of({**self._kept, **self.values()}) if sim[2] == place]
            except Exception:  # noqa: BLE001 (a preview never stops the pop-up)
                sims = []
            exact = [sid for sid, label, _p in sims if label == name]
            loose = [sid for sid, label, _p in sims if name in label.split() or label in name]
            focus = (exact or loose or [None])[0]
        if focus != self.preview_focus:
            # a step that never reaches its sample shows here (Tier Vote: a click in the Steps list changed nothing)
            log.debug("plugin steps: %s picks sample %s", path[-1] if path else "?", focus)
            self.preview_focus = focus
            if hasattr(self._grab, "focus"):
                self._grab.focus = focus

    def canvas_choices(self) -> dict[str, Any]:
        """The form as it stands, as the leaf's settings (source_preview.CanvasDraft shows them on the canvas), with
        the alert whose tab is open for a plugin that keeps one (`canvas_pick`)."""
        return {**self._kept, **self.values(), **self.canvas_pick()}

    def canvas_pick(self) -> dict[str, str]:
        key = getattr(self._cls, "canvas_pick", None)
        return {key: self.preview_focus} if key and self.preview_focus else {}

    def _sync_tabs(self) -> None:
        """A tab whose cards are all hidden (Your Key with a free voice), or a place you aren't signed in to,
        hides; off it, the first shown is picked."""
        if not self.tab_buttons:
            return
        gone = getattr(self, "unregistered", set())
        for button, frames in zip(self.tab_buttons, self.tab_frames):
            button.setVisible(button.text() not in gone and any(self._frame_shown(f) for f in frames))
        current = self.tabs.currentIndex() if self.tabs is not None else 0
        if self.tab_buttons[current].isHidden():
            shown = [i for i, b in enumerate(self.tab_buttons) if not b.isHidden()]
            if shown:
                self._pick_tab(shown[0])

    # A plugin's own cards (`cards`, Text to Speech): titled cards in its order, rows that show only for a pick
    # (`shows_when`), drop-downs that follow another (`follows`), buttons under a card (`card_buttons`) ----------

    def _carded(self, cls: type, cards: tuple, defaults: dict[str, Any], settings: dict[str, Any],
                home: QVBoxLayout | None = None) -> None:
        """(mockup 54, user 2026-12-05 "updated to fit the current layout for version 1") each card titled, names
        above their boxes, on/offs as switch lines, a card's buttons at its foot in Apply's sky blue."""
        switches = dict(getattr(cls, "card_switches", None) or {})  # a card's on/off beside its title (Follow ●)
        named = {key for _title, keys in cards for key in keys} | set(switches.values())
        named |= set(getattr(cls, "unshown", None) or ())  # kept as saved, never on a card (a tab taken away)
        leftover = [k for k in defaults if k not in named] + [k for k in self.secrets if k not in named]
        buttons = dict(getattr(cls, "card_buttons", None) or {})
        statuses = dict(getattr(cls, "card_status", None) or {})  # {card title: fn() -> (linked, words)}
        self.card_statuses = statuses
        # {card title: keys shown only while not linked} (user 2026-12-10: Chat Walkers said Connected but still
        # asked for the extension's code): once linked, the card shows the green chip and Disconnect instead
        self.card_link_fields: dict[str, tuple] = dict(getattr(cls, "card_link_fields", None) or {})
        self.linked_cards: dict[str, bool] = {}
        self.link_chips: dict[str, QLabel] = {}
        self.card_button_rows: dict[str, list[QPushButton]] = {}
        self.status_lines: dict[str, tuple[QLabel, QLabel]] = {}
        follows = getattr(cls, "follows", None)  # (a source's own `follows` property, a vertical twin's, isn't it)
        self.follows: dict[str, tuple[str, Any]] = dict(follows) if isinstance(follows, dict) else {}
        self.shows_when: dict[str, tuple[str, tuple]] = dict(getattr(cls, "shows_when", None) or {})
        # `greys_when`: {key: ((field, ...), fn(values) -> bool)}: the box is greyed while fn says so (Goal tracker's
        # Count while Start From My Real Count reads it)
        self.greys_when: dict[str, tuple[tuple[str, ...], Any]] = dict(getattr(cls, "greys_when", None) or {})
        # `notes`: {key: ((field, ...), fn(values) -> words)}: a small grey line under the box, hidden when empty
        # (Goal tracker: why a real count couldn't be read)
        self.notes: dict[str, tuple[tuple[str, ...], Any]] = dict(getattr(cls, "notes", None) or {})
        self.note_labels: dict[str, QLabel] = {}
        for key in self.follows:  # a drop-down you can also type in (a voice id of your own)
            self.choices.setdefault(key, ())
        units = {k: _label_unit(k) for k in defaults if _label_unit(k) and k not in self.ranges}
        units.update(getattr(cls, "units", None) or {})
        self.units = units
        self.fields = _Lazy(self._build_card_of, self.fields)
        self.rows = _Lazy(self._build_card_of, self.rows)
        # (Dew, 0.6 build 1: Alerts took 0.8 s to open) a store plugin's card gets its boxes the first time its tab
        # shows (or a box of it is asked for): Alerts has 70-odd cards of which one shows at a time. Cards whose
        # fields others follow or hide by are made at once.
        lazy = self._stash is not None and len(cards) > 6
        drivers = ({s for s, _ in self.follows.values()} | set(self.follows)  # follows' lists: made at once
                   | {s for rules in (self.greys_when, self.notes) for sources, _ in rules.values() for s in sources})
        self._watched: set[str] = set()
        self._unbuilt: dict[str, Any] = {}
        self._card_of_key: dict[str, str] = {}
        self._planned: dict[str, list[str]] = {}
        self._lazy_values: dict[str, Any] = {}

        def build(title: str, keys: list[str], frame: QWidget, box: QVBoxLayout) -> None:
            if switches.get(title) in defaults:  # the title line holds the card's switch: what's under it follows
                key = switches[title]
                heading = box.itemAt(0).widget()
                box.removeWidget(heading)
                if self.labels.get(key):  # (user 2026-12-06 "Movement is written too many times") the switch's own
                    heading.setText(tt(self.labels[key]))  # words on the title line, not the tab's name again
                top = QWidget()
                top.setStyleSheet("background: transparent;")
                line = QHBoxLayout(top)
                line.setContentsMargins(0, 0, 0, 0)
                line.addWidget(heading, 1)
                switch = self._field(key, defaults[key], settings.get(key, defaults[key]))
                switch.setAccessibleName(tt(title))
                line.addWidget(switch)
                box.insertWidget(0, top)
                self.rows[key] = top
                keys = [key, *[k for k in keys if k != key]]
            small: list[tuple[str, QWidget]] = []  # number boxes in a row share one line (Every, Warning, Break)
            places = [k for k in keys if _platform_of(k) and isinstance(defaults.get(k), bool)]
            for key in keys:
                if key == switches.get(title):
                    continue  # on the title line
                if key in places:  # (user 2026-12-03) the places two across, each with its logo, where the first is
                    if key == places[0]:
                        self._small_line(box, small, units)
                        grid = QWidget()
                        grid.setStyleSheet("background: transparent;")
                        lay = QVBoxLayout(grid)
                        lay.setContentsMargins(0, 0, 0, 0)
                        _platform_grid(lay, [(k, self._field(k, defaults[k], settings.get(k, defaults[k])))
                                             for k in places])
                        box.addWidget(grid)
                        for k in places:
                            self.rows[k] = grid
                    continue
                if self._plain_number(key, defaults) or self._unit_float(key, defaults, units):
                    if small and isinstance(small[-1][1], QComboBox):
                        self._small_line(box, small, units)  # numbers and drop-downs each keep their own lines
                    small.append((key, self._field(key, defaults[key], settings.get(key, defaults[key]))))
                    continue
                if self._short_choice(key):  # (user 2026-12-09 "organize the dropdowns") snug, two to a line
                    if small and not isinstance(small[-1][1], QComboBox):
                        self._small_line(box, small, units)
                    widget = self._field(key, defaults[key], settings.get(key, defaults[key]))
                    snug_combo(widget)
                    small.append((key, widget))
                    continue
                self._small_line(box, small, units)
                row = self._card_row(key, defaults, settings)
                if row is None:
                    continue
                few = dict.get(self.fields, key)
                if self._few_words(key) and isinstance(few, QComboBox):  # (user 2026-12-10 "the gap too wide")
                    few.setStyleSheet(few.styleSheet().replace(BOLD_COMBO, ""))  # like the snug ones sharing a line
                    snug_combo(few)
                box.addWidget(row)
                self.rows[key] = row
            self._small_line(box, small, units)
            if title in statuses:  # (user 2026-12-06) how it's linked, said plainly above its buttons
                self._status_line(box, title, statuses[title])
            line = QHBoxLayout()
            line.setSpacing(8)
            for text, job in buttons.get(title, ()):
                button = QPushButton(tt(text))
                # (user 2026-12-06 "connect should be green and disconnect should be red") colour per job: a link
                # made green, a link undone red, anything else (Test Voice) Apply's sky blue
                colours = (theme.SAVE_COLORS if text in CONNECT_WORDS else UNLINK_COLORS
                           if text in DISCONNECT_WORDS else theme.APPLY_COLORS)
                button.setStyleSheet(theme.button_style(16, "7px 18px") + colours)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setAutoDefault(False)  # Enter means Save
                button.clicked.connect(lambda _=False, j=job, t=title: self._card_job(j, t))
                button.setProperty("linkJob", "on" if text in CONNECT_WORDS else "off" if text in DISCONNECT_WORDS
                                   else "")
                self.card_button_rows.setdefault(title, []).append(button)
                line.addWidget(button)
            if title in statuses and buttons.get(title):  # linked: "✓ Connected" as a green chip, Disconnect beside it
                from sprigcast.app.stream_dialog import CONNECTED_CHIP

                chip = QLabel()
                chip.setTextFormat(Qt.TextFormat.RichText)
                chip.setStyleSheet(CONNECTED_CHIP)
                chip.hide()
                line.insertWidget(0, chip)
                self.link_chips[title] = chip
            if buttons.get(title) or title in statuses:
                line.addStretch(1)
                box.addLayout(line)
            if title in statuses:
                self._show_status(title)
            self.card_frames[title] = (frame, [k for k in keys if k in self.rows] or keys)

        for index, (title, keys) in enumerate(cards):
            keys = [k for k in keys if k in defaults or k in self.secrets] + (
                leftover if index == len(cards) - 1 else [])
            frame, box = card_section(tt(title), 10)
            self._planned[title] = keys
            self.card_frames[title] = (frame, list(keys))
            owned = keys + ([switches[title]] if switches.get(title) in defaults else [])
            if lazy and index and not drivers.intersection(owned):
                for key in owned:
                    self._card_of_key.setdefault(key, title)
                    if key in defaults:
                        self._lazy_values[key] = settings.get(key, defaults[key])
                self._unbuilt[title] = lambda t=title, k=keys, f=frame, b=box: build(t, k, f, b)
            else:
                build(title, keys, frame, box)
            (self._stash if self._stash is not None else home if home is not None else self.body).addWidget(frame)
        for key, (source, fill) in self.follows.items():
            self._refill(key, fill, self._value_of(source))
        self._filled_for = {key: self._value_of(source) for key, (source, _) in self.follows.items()}
        self._watch_drivers()
        self._show_rows()

    def _watch_drivers(self) -> None:
        """A field others follow or hide by: a change of it fills and shows them again (once each, once made)."""
        greyers = {s for rules in (getattr(self, "greys_when", {}), getattr(self, "notes", {}))
                   for sources, _ in rules.values() for s in sources}
        live = set(getattr(self._cls, "live_choices", None) or {})
        lively = {k for k in dict.keys(self.fields) if k not in live} if live else set()
        for source in {s for s, _ in self.follows.values()} | {
                w for rule in self.shows_when.values() for w in settings_parts.rule_reads(rule)} | greyers | lively | (
                {"custom_look", "card_color"} if self._seasonal_card() else set()):
            widget = dict.get(self.fields, source)
            if widget is None or source in self._watched:
                continue
            self._watched.add(source)
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(lambda _=0: self._follow())
                if widget.isEditable():  # a bloom's name typed in
                    widget.editTextChanged.connect(lambda _="": self._follow())
            elif isinstance(widget, QCheckBox):
                widget.toggled.connect(lambda _=False: self._follow())
            elif isinstance(widget, Choice):  # a pick laid out as one pill (`pick_pills`)
                widget.group.idToggled.connect(lambda _id, on: self._follow() if on else None)
            elif isinstance(widget, QAbstractSpinBox) and hasattr(widget, "valueChanged"):  # (a live list's source)
                widget.valueChanged.connect(lambda _=0: self._follow())
            elif isinstance(widget, (QLineEdit, QPlainTextEdit)):  # (user 2026-12-21, Alerts) a picked GIF shows Layout and Size at once
                if getattr(self, "_typed_follow", None) is None:  # (it showed them only on reopening)
                    self._typed_follow = QTimer(self, singleShot=True, interval=150)
                    self._typed_follow.timeout.connect(self._follow)
                widget.textChanged.connect(lambda *_: self._typed_follow.start())

    def _build_card_of(self, key: str) -> bool:
        """A box asked for before its card was made: the card is made now. True when the key then has one."""
        title = getattr(self, "_card_of_key", {}).get(key)
        if title is None or title not in self._unbuilt:
            return False
        self._build_card(title)
        return True

    def _build_card(self, title: str) -> None:
        make = self._unbuilt.pop(title, None)
        if make is None:
            return
        make()
        self._watch_drivers()
        for key in self._planned.get(title, ()):
            self._lazy_values.pop(key, None)
        later = getattr(self, "_set_later", {})
        for key, owner in list(self._card_of_key.items()):
            if owner == title:
                self._lazy_values.pop(key, None)
                if key in later:  # set while its card wasn't made (set_quietly)
                    self._set(key, later.pop(key))

    def set_quietly(self, key: str, value: Any) -> None:
        """Set a box without making its card: one not made yet keeps the value for when it is (Copy Look to All
        Alerts writes 20 boxes on each of 23 alerts; making 90 cards for it held the pop-up)."""
        if key in getattr(self, "_lazy_values", {}) and key not in dict.keys(self.fields):
            self._lazy_values[key] = value
            self.__dict__.setdefault("_set_later", {})[key] = value
        else:
            self._set(key, value)

    def build_all_cards(self) -> None:
        """Every card made now (a test, or anything that reads every box)."""
        for title in list(getattr(self, "_unbuilt", {})):
            self._build_card(title)

    def _card_job(self, job, title: str) -> None:
        job(self.values(), self.typed_secrets(), self)
        if title in getattr(self, "card_statuses", {}):  # watch it settle (Connect takes a moment)
            self._watch_status(title, 20)

    def _watch_status(self, title: str, left: int) -> None:
        if not self.isVisible() and left < 20:
            return
        self._show_status(title)
        if left > 0:
            QTimer.singleShot(750, self, lambda: self._watch_status(title, left - 1))

    def _status_line(self, box: QVBoxLayout, title: str, _fn) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(10, 10)
        words = QLabel()
        words.setWordWrap(True)
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(words, 1)
        box.addLayout(row)
        self.status_lines[title] = (dot, words)

    def _show_status(self, title: str) -> None:
        """Linked: a green dot and "Connected", Connect hidden; not: a grey dot and its words, Disconnect hidden."""
        fn = self.card_statuses.get(title)
        if fn is None:
            return
        try:
            linked, words = fn()
        except Exception:  # noqa: BLE001 (a status line never stops the pop-up)
            log.debug("card status failed", exc_info=True)
            return
        words = str(words or "").strip()
        linked = bool(linked)
        dot, label = self.status_lines.get(title, (None, None))
        chip = self.link_chips.get(title)
        if chip is not None:  # linked: the chip says it, the grey line and the code box go
            chip.setText(f"✓&nbsp; <b>{html.escape(words or tt('Connected'))}</b>")
            chip.setVisible(linked)
            for part in (dot, label):
                if part is not None:
                    part.setVisible(not linked)
        if dot is not None:
            colour = theme.ACCENT if linked else theme.LABEL
            from sprigcast.app import status_mark

            status_mark.show(dot, "on" if linked else "off", colour, 10)
            text = tt("Connected") if linked and not words else words[:1].upper() + words[1:]
            label.setText(text)
            label.setStyleSheet(f"color: {theme.ACCENT if linked else theme.TEXT}; font-weight: 800;"
                                " background: transparent;")
        for button in self.card_button_rows.get(title, []):
            job = button.property("linkJob")
            button.setVisible(not ((job == "on" and linked) or (job == "off" and not linked)))
        if self.linked_cards.get(title) != linked:
            self.linked_cards[title] = linked
            if self.card_link_fields.get(title):
                self._show_rows()

    def _plain_number(self, key: str, defaults: dict[str, Any]) -> bool:
        """A whole number with no slider or list of its own: a small box that shares a line."""
        value = defaults.get(key)
        return (isinstance(value, int) and not isinstance(value, bool) and key not in self.ranges
                and key not in self.choices and key not in self.secrets)

    def _unit_float(self, key: str, defaults: dict[str, Any], units: dict) -> bool:
        """(Dew's sweep 54) a decimal with a unit and nothing else (Clip Player's Speed ×) lines up with the small
        boxes beside it; a time (seconds, minutes) keeps its own H:M:S boxes."""
        value = defaults.get(key)
        return (isinstance(value, float) and bool(units.get(key)) and key not in ("seconds", "minutes")
                and key not in self.ranges and key not in self.choices and key not in self.secrets)

    def _short_choice(self, key: str) -> bool:
        """A fixed list of a few short words (Speed, Quality, Corner): a snug drop-down that shares a line. Lists
        made from the garden (sources, blooms, rewards) keep the whole width: their names can be long."""
        if key in self.shows_when:  # one shown or hidden alone keeps its own line (snug there: _few_words)
            return False
        return self._few_words(key)

    def _few_words(self, key: str) -> bool:
        """A fixed list of a few short words."""
        options = self.choices.get(key)
        if options is None or callable(options) or key in self.secrets or key in self.follows:
            return False
        try:
            words = [str(label) for _, label in options]
        except (TypeError, ValueError):
            return False
        return 0 < len(words) <= 12 and max(len(w) for w in words) <= 22

    def _small_line(self, box: QVBoxLayout, small: list, units: dict) -> None:
        """Up to three small boxes side by side, each name over its box and its unit (min) beside it, outside."""
        any_unit = any(units.get(k) for k, _ in small)
        lists = any(isinstance(w, QComboBox) for _, w in small)
        across = 2 if any_unit or lists else 3  # a unit beside each box (or a drop-down): two fit the pop-up
        group: list = []  # (Dew's sweep 54) every box of these lines one width, every unit spot one width: columns line up
        if small:
            self._small_groups = getattr(self, "_small_groups", [])
            self._small_groups.append(group)
        while small:
            part, small[:] = small[:across], small[across:]
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(18)
            for key, widget in part:
                cell = QVBoxLayout()
                cell.setSpacing(6)
                cell.addWidget(_bold(self._name(key)))
                boxed = QHBoxLayout()
                boxed.setSpacing(6)
                boxed.addWidget(widget)
                unit = units.get(key, "")
                mark = None
                if any_unit:  # a box with no unit keeps an empty spot, so the next box starts where the others do
                    mark = QLabel(tr(unit) if unit else "")
                    mark.setStyleSheet(NAME_CSS)
                    boxed.addWidget(mark)
                group.append((widget, mark))
                boxed.addStretch(1)
                cell.addLayout(boxed)
                line.addLayout(cell)
                self.rows[key] = row
            line.addStretch(1)
            box.addWidget(row)

    def _card_row(self, key: str, defaults: dict[str, Any], settings: dict[str, Any]) -> QWidget | None:
        """One row: an on/off as its name and switch, anything else its name above its box."""
        if key in self.secrets:
            widget: QWidget = QLineEdit(read_secret(self.secrets[key]))
            widget.setStyleSheet(FIELD_STYLE)
            widget.setEchoMode(QLineEdit.EchoMode.Password)
            if key in self.placeholders:
                widget.setPlaceholderText(tr(self.placeholders[key]))
            self.secret_fields[key] = widget
        elif key in defaults:
            widget = self._field(key, defaults[key], settings.get(key, defaults[key]))
            if key in TIPS:
                (self.fields.get(key) or widget).setToolTip(tr(TIPS[key]))
            if key in self.follows and isinstance(widget, QComboBox):
                widget.setEditable(True)
                if key in self.placeholders and widget.lineEdit() is not None:
                    _empty_pick(widget, tr(self.placeholders[key]))
            if isinstance(widget, QComboBox):
                widget.setStyleSheet(widget.styleSheet() + BOLD_COMBO)
        else:
            return None
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        lines = QVBoxLayout(row)
        lines.setContentsMargins(0, 0, 0, 0)
        if isinstance(defaults.get(key), bool) and key not in self.secrets:
            _switch_line(lines, self._name(key), widget)
        elif isinstance(widget, TimeBoxes):  # Hours : Minutes : Seconds name themselves
            lines.addWidget(widget, 0, Qt.AlignmentFlag.AlignLeft)
        elif getattr(self, "units", {}).get(key) and isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            beside = QHBoxLayout()  # (user 2026-12-05) "Hide After  [4.00] s": the unit outside the box
            beside.setSpacing(6)
            beside.addWidget(widget)
            mark = QLabel(tr(self.units[key]))
            mark.setStyleSheet(NAME_CSS)
            beside.addWidget(mark)
            beside.addStretch(1)
            column = QVBoxLayout()
            column.setSpacing(6)
            column.addWidget(_bold(self._name(key)))
            column.addLayout(beside)
            lines.addLayout(column)
        elif key in (getattr(self._cls, "tables", None) or {}):  # a table names its own columns; the card, the list
            lines.addWidget(widget)
        elif key in self.labels and not self.labels[key]:  # labels {key: ""}: the box alone, its card names it
            lines.addWidget(widget)
        else:
            lines.addLayout(_above(self._name(key), widget))
        if key in getattr(self, "notes", {}):  # `notes`: a small line under the box, its words from fn(values)
            note = QLabel()
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; background: transparent;")
            note.setVisible(False)
            lines.addWidget(note)
            self.note_labels[key] = note
        return row

    def _name(self, key: str) -> str:
        """A field's name: the plugin's own for it (labels: "Words" in the Follow card), else the shared one."""
        if key == "monthly_reset":  # (Petal 12-31) it had three names: one in every plugin
            return _title_label(key)
        if key in (getattr(self._cls, "size_picks", None) or {}):
            return tt(self._cls.size_picks[key][1])
        return tt(self.labels[key]) if key in self.labels else _title_label(key)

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
            if _store_plugin(self._cls):
                from sprigcast.app import shown_places

                options = shown_places.offered(options, current, self._cls)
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
        self._live_refill()
        values = self.values()
        for key, (source, fill) in self.follows.items():
            if self._filled_for.get(key) != values.get(source):
                self._refill(key, fill, values.get(source), keep=False)
        self._filled_for = {key: values.get(source) for key, (source, _) in self.follows.items()}
        self._show_rows()

    def _seasonal_card(self) -> bool:
        """A plugin drawn on SprigCast's card, which follows the season (captions and the ticker don't)."""
        return ("custom_look" in self.defaults and _store_plugin(self._cls)
                and getattr(self._cls, "kind", "") not in ("ticker", "live_captions", "instant_replay"))

    def _show_rows(self) -> None:
        values = self.values()
        shown: dict[str, bool] = {}
        planned = [k for keys in getattr(self, "_planned", {}).values() for k in keys]
        for key in [*dict.keys(self.rows), *planned]:
            if key in shown:
                continue
            rule = self.shows_when.get(key)
            # a rule's values None: shown while that field has anything (a bloom picked to switch to)
            shown[key] = rule is None or settings_parts.rule_met(rule, values.get)
            if any(key in keys and self.linked_cards.get(title) for title, keys in
                   getattr(self, "card_link_fields", {}).items()):
                shown[key] = False  # linked: its code is used up
            if key == "accent_color" and shown[key] and self._seasonal_card():
                from sprigcast.core import cards

                shown[key] = style.accent_shows(values, cards.LOOK_BASE)
            row = dict.get(self.rows, key)
            if row is not None:
                row.setVisible(shown[key])
                grey = getattr(self, "greys_when", {}).get(key)
                box = dict.get(self.fields, key) if grey is not None else None
                if box is not None:  # the box alone (Count shares its line with Target)
                    greyed = bool(grey[1](values))
                    box.setEnabled(not greyed)
                    box.setToolTip(tr("Read from your places while Start From My Real Count is on") if greyed else "")
                    if greyed and box.graphicsEffect() is None:  # the box keeps its own colours: faded
                        fade = QGraphicsOpacityEffect(box)
                        fade.setOpacity(0.4)
                        box.setGraphicsEffect(fade)
                    elif not greyed and box.graphicsEffect() is not None:
                        box.setGraphicsEffect(None)
                note = getattr(self, "note_labels", {}).get(key)
                if note is not None:
                    try:
                        words = str(self.notes[key][1](values) or "")
                    except Exception:  # noqa: BLE001 (a note never stops the pop-up)
                        log.debug("settings note failed", exc_info=True)
                        words = ""
                    note.setText(words)
                    note.setVisible(bool(words))
                    button = getattr(self, "note_actions", {}).get(key)  # `note_buttons`: its own small button (Pair)
                    if button is not None:
                        button.setVisible(bool(words) and bool(button.wanted(values)))
        for grid in getattr(self, "thing_grids", []):  # its prices are the shown rows' (Dew, build 11: all said 1000)
            grid.refresh()
        parked = getattr(self, "_parked", {})
        for frame, keys in self.card_frames.values():  # a card whose rows are all hidden hides too
            want = any(shown.get(k, True) for k in keys) or not keys
            if frame in parked:
                parked[frame] = want  # shown (or not) when its tab first opens
            else:
                frame.setVisible(want)
        if getattr(self, "stepped", False):
            from sprigcast.app import plugin_steps, step_cards

            step_cards.sync(self)
            plugin_steps.sync_steps(self, shown)
            if getattr(self, "step_page", None) is not None:
                plugin_steps.fit_units(self.step_page, tuple(
                    row for key, row in dict.items(self.rows) if row is not None and not shown.get(key, True)))
        self._sync_tabs()
        if getattr(self, "_listed_sync", None) is not None:
            self._listed_sync()
        if self.isVisible():
            self.adjustSize()

    def typed_secrets(self) -> dict[str, str]:
        return {key: edit.text().strip() for key, edit in self.secret_fields.items()}

    def _row_buttons(self) -> list[tuple[str, QWidget]]:
        """`row_buttons` {key: (name, button words, fn(values, dialog))}: a row with the plugin's name and a plain
        button that calls it, placed by its key in `steps` (Aster's Tier Board, "Open Board"). Nothing is saved."""
        rows = []
        for key, (name, words, fn) in dict(getattr(self._cls, "row_buttons", None) or {}).items():
            # words and fn may be tuples: several buttons on the one row (Discord's Test and Connect)
            pairs = list(zip(words, fn, strict=True)) if isinstance(words, tuple) else [(words, fn)]
            buttons = []
            for one, call in pairs:
                button = QPushButton(tt(one))
                # (user 2026-12-06 "connect should be green") a row's Connect too (Discord's channels)
                button.setStyleSheet(theme.button_style(14, "6px 14px") + (theme.SAVE_COLORS if one in CONNECT_WORDS else ""))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setFixedHeight(30)  # (after the style: 30 tall, so the 14 px radius stays round)
                button.setAutoDefault(False)  # Enter means Save
                button.clicked.connect(lambda _=False, c=call: c(self.values(), self))
                buttons.append(button)
            if len(buttons) == 1:
                control = buttons[0]
            else:
                control = QWidget()
                line = QHBoxLayout(control)
                line.setContentsMargins(0, 0, 0, 0)
                line.setSpacing(8)
                for button in buttons:
                    line.addWidget(button)
            self.labels.setdefault(key, name)
            rows.append((key, control))
        return rows

    def _live_refill(self) -> None:
        """`live_choices` {key: fn(values) -> [(value, label)]}: the list read again from the other settings as they
        are now; the one picked stays while it's still offered."""
        live = dict(getattr(self._cls, "live_choices", None) or {})
        if not live:
            return
        values = self.values()
        for key, fill in live.items():
            box = dict.get(self.fields, key)
            if not isinstance(box, QComboBox):
                continue
            try:
                options = [(data, str(label)) for data, label in fill(values)]
            except Exception:  # noqa: BLE001 - a list that can't be read now: the one there stays
                log.info("settings: a live list couldn't be read", exc_info=True)
                continue
            if options == [(box.itemData(i), box.itemText(i)) for i in range(box.count())]:
                continue
            current = box.currentData()
            box.blockSignals(True)
            box.clear()
            for data, label in options:
                box.addItem(label, data)
            box.setCurrentIndex(max(0, box.findData(current)))
            box.blockSignals(False)
            if box.currentData() != current:
                box.currentIndexChanged.emit(box.currentIndex())

    def _secret_rows(self) -> list[tuple[str, QWidget]]:
        rows = []
        for key in self.secrets:
            edit = QLineEdit(read_secret(self.secrets[key]))
            edit.setStyleSheet(FIELD_STYLE)
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.secret_fields[key] = edit
            rows.append((key, edit))
        return rows

    def _field(self, key: str, default: Any, value: Any) -> QWidget:
        if getattr(self, "stepped", False):  # (Petal's plugins11) a plugin's own kind of control
            from sprigcast.app import step_controls

            own = step_controls.field_for(self, key, default, value, FIELD_STYLE)
            if own is not None:
                return own
        if key in self.camera_keys and isinstance(default, str):  # (Marigold 12-27, Critter Faces as a tool) a camera
            box = combo(more=BOLD_COMBO)  # leaf of the garden by name; its id is what's kept
            box.addItem(tt(str(getattr(self._cls, "camera_blank", "") or "No Camera")), "")  # (Marigold: "Any Camera")
            for leaf in camera_leaves(self.collection):
                box.addItem(leaf.name, leaf.id)
            index = box.findData(str(value or ""))
            if index < 0 and value:  # a camera leaf gone since: kept, so the plugin finds it again if it comes back
                box.addItem(tr("Missing Camera"), str(value))
                index = box.count() - 1
            box.setCurrentIndex(max(0, index))
            self.fields[key] = box
            return box
        if key in self.camera_keys and isinstance(default, list):  # (user 12-28) several cameras at once
            from sprigcast.app.cameras_pick import CamerasPick

            box = CamerasPick(self.collection, value, self.labels.get(key, "Cameras"))
            self.fields[key] = box
            return box
        if key in self.bloom_keys and isinstance(default, list):  # (user 12-27 "Pick Button") Shows In: many blooms
            from sprigcast.app.shows_in import ShowsIn

            box = ShowsIn(self.collection, value, lambda: self.fields.get("every_bloom"))
            self.fields[key] = box
            return box
        if key in self.bloom_keys and isinstance(default, str):  # (user 2026-12-05) a bloom picker, not a text box
            box = combo(more=BOLD_COMBO)
            box.setEditable(True)
            box.addItem("", "")
            for name in _bloom_names(self.collection):
                box.addItem(name, name)
            index = box.findData(str(value or ""))
            if index >= 0:
                box.setCurrentIndex(index)
            else:  # a bloom renamed or gone since: its name stays
                box.setEditText(str(value or ""))
            if key in self.placeholders and box.lineEdit() is not None:
                _empty_pick(box, tr(self.placeholders[key]))
            self.fields[key] = box
            return box
        if key == "seconds" and isinstance(default, float) and self.kind in COUNTDOWN_KINDS:  # (mockup 54) H : M : S
            box = TimeBoxes(value)
            self.fields[key] = box
            return box
        if key in (getattr(self._cls, "punishment_cards", None) or ())[1:]:  # (user 2026-12-27) each line a card
            from sprigcast.app.punishment_cards import Lines

            self.fields[key] = Lines(value)
            return self.fields[key]
        listed = getattr(self._cls, "list_cards", None) or {}
        if key in listed and isinstance(default, str):  # (user 2026-12-27) a list of lists: cards, not a long table
            from sprigcast.app.list_cards import ListCards

            self.fields[key] = ListCards(str(value), listed[key])
            return self.fields[key]
        own = getattr(self._cls, "own_fields", None) or {}
        if key in own and isinstance(default, str):  # a plugin's own editor for a text setting (Tier Vote's tiers):
            # fn(text, dialog) -> a widget with text(), setText() and textChanged, like a text box
            self.fields[key] = own[key](str(value), self)
            return self.fields[key]
        tables = dict(getattr(self._cls, "tables", None) or {})
        if key in tables and isinstance(default, str):  # (Dew 2026-12-06) "a | b | c" lines as a table with columns
            from sprigcast.app.table_editor import TableEditor

            from sprigcast.app import shown_places

            gone = shown_places.hidden() if len(shown_places.made_for(self._cls)) > 1 else ()
            named = dict(getattr(self._cls, "labels", None) or {})  # the plugin's own name for it wins, as on its row
            editor = TableEditor(str(value), tables[key], self.collection, field_style=FIELD_STYLE, gone=gone,
                                 add_tip=tr("Add to {name}", name=tt(named.get(key) or _title_label(key))),
                                 ready_row=key not in getattr(self._cls, "empty_tables", ()))
            self.fields[key] = editor
            return editor
        if key == "socials" and self.kind == "socials" and isinstance(default, str):  # (user 2026-12-03) rows
            import sys

            from sprigcast.app.socials_editor import SocialsEditor

            editor = SocialsEditor(str(value), sys.modules[self._cls.__module__], field_style=FIELD_STYLE)
            self.fields[key] = editor
            return editor
        if key == "corners" and key not in self.choices:  # (mockup 54) Round | Leaf | Square as one pill
            picker = crisp_pill(Choice(style.CORNERS, value if value in style.CORNER_NAMES else default, pill=True))
            for chip in picker.group.buttons():
                chip.setMinimumHeight(28)
            self.fields[key] = picker
            return picker
        if key == "font" and isinstance(default, str) and not default.lower().endswith((".ttf", ".otf")):
            # (user 2026-12-22 "add all the fonts available to windows mac and linux") the short list, then every
            # installed font A-Z, added the first time the list opens or the box is typed in (fast to show)
            box = combo(cls=FontBox, more=BOLD_COMBO)
            box.setEditable(True)
            box.addItem(tr("SprigCast's Own"), "")
            for family in style.FONTS[1:]:
                box.addItem(tr(family), family)
            index = box.findData(value)
            if index >= 0:
                box.setCurrentIndex(index)
            else:
                box.setEditText(str(value))
            self.fields[key] = box
            return box
        if key == "text_scale":  # snug, the number in the middle
            box = _number(min(200, max(50, int(value or 100))), 50, 200, "" if self.stepped else "%")
            box.setSingleStep(10)
            self.fields[key] = box
            return box  # (with steps, plugin_steps._row puts the % beside the box, as on every other row)
        live = dict(getattr(self._cls, "live_choices", None) or {})
        if key in live:  # (Aster) a drop-down the plugin fills from the other settings, read again as they change
            box = combo(more=BOLD_COMBO)
            try:
                options = list(live[key](dict(getattr(self, "_opened_with", None) or {})))
            except Exception:  # noqa: BLE001 - nothing to offer yet
                log.info("settings: a live list couldn't be read", exc_info=True)
                options = []
            for data, label in options:
                box.addItem(str(label), data)
            box.setCurrentIndex(max(0, box.findData(value)))
            self.fields[key] = box
            return box
        if key in self.choices:
            options = self.choices[key]
            try:
                options = list(_list_of(options, self.collection) if callable(options) else options)
            except Exception:
                options = []
            if _store_plugin(self._cls):
                from sprigcast.app import shown_places

                options = shown_places.offered(options, value, self._cls)
            if key in self.reward_picks:
                from sprigcast.app.card import ElideCombo

                box = combo(9, ElideCombo, BOLD_COMBO)
            else:
                box = combo(more=BOLD_COMBO)
            for data, label in options:  # a fixed list's words in Title Case ("Bottom Right"); devices as named
                box.addItem(str(label) if callable(self.choices[key]) else tt(str(label)), data)
            index = box.findData(value)
            if index < 0 and value not in (None, ""):  # a device that isn't plugged in now stays picked
                # (Thyme) a choice this system doesn't offer, saved elsewhere, by its own name (kept_choices)
                kept = dict((getattr(self._cls, "kept_choices", None) or {}).get(key) or {})
                box.addItem(tt("A Reward Not Listed") if key in self.reward_picks
                            else tt(kept[value]) if value in kept else str(value), value)
                index = box.count() - 1
                if value in kept:  # (never a device's or a reward's name)
                    log.info("settings: %s is %s, not one of its choices now: kept", key, value)
            box.setCurrentIndex(max(0, index))
            if key in self.reward_picks:  # what to do while none is picked, else its whole name
                def tip(_=0, b=box) -> None:
                    b.setToolTip(b.currentText() if b.currentData() else
                                 tr("Make rewards in Tools › Chat › Rewards, then pick one here."))
                box.currentIndexChanged.connect(tip)
                tip()
                from sprigcast.app import shown_places

                shown_places.lock(box, self.reward_picks[key][0])
            self.fields[key] = box
            return box
        if isinstance(default, bool):
            box = Switch()  # (user 2026-12-03) switches, never tick boxes
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            box.setChecked(bool(value))
            self.fields[key] = box
            return box
        if isinstance(default, (int, float)) and not isinstance(default, bool) and key in self.ranges:
            # a slider to drag, the number beside it to type
            least, most, step, suffix = self.ranges[key]
            if isinstance(default, float):  # (user 2026-12-24 "yes") decimals get a slider too, in steps
                box, slider = _decimal_slider(default, value, least, most, step)
            else:
                box = _number(default, int(least), int(most))  # (user 2026-12-03) the unit beside the box, not in it
                box.setSingleStep(int(step))
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setRange(int(least), int(most))
                slider.setSingleStep(int(step))
                try:
                    box.setValue(int(value))
                except (TypeError, ValueError):
                    box.setValue(int(default))
                slider.setValue(box.value())
                slider.valueChanged.connect(box.setValue)
                box.valueChanged.connect(slider.setValue)
            slider.setAccessibleName(_label(key))
            self.fields[key] = box
            # (user 12-27 "it ask for numbers so having off makes no sense") a number box shows numbers only, 0 as
            # 0 with its unit; a thing that can be off has its own switch row (`shows_when` hides the number with it)
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(12)
            if self.stepped and not wants_slider(self._cls, key, suffix):
                layout.addStretch(1)  # (user 12-27) a number you'd type: the box alone, still in the boxes' line
                slider.setParent(row)
                slider.hide()
                if isinstance(box, _TidyNumber):  # (Petal 12-31) typed alone it's 30, not 30.0
                    box.tidy = True
                    box.setDecimals(box.decimals())  # (Qt writes its number again)
            else:
                layout.addWidget(slider, 1)
            box_w, unit_w = self._slider_widths()
            box.setFixedWidth(max(box.width(), box_w))  # (Dew's sweep 48) every slider's box one width, in line
            with_commas(box, suffix)
            self._slider_boxes.append(box)  # (and again once shown: the app may give a box more room as it polishes)
            layout.addWidget(box)
            unit = QLabel(tr(suffix.strip()) if suffix.strip() else "")  # an empty one keeps the boxes in line
            unit.setStyleSheet(NAME_CSS.replace("font-weight: 800", "font-weight: 700"))
            unit.setFixedWidth(unit_w)  # the widest unit's room on every row ("min" beside "%" or none)
            layout.addWidget(unit)
            if not unit_w:
                unit.hide()
            return row
        if isinstance(default, int):
            box = CountBox()
            typed = (getattr(self._cls, "typed", None) or {}).get(key)
            box.setRange(*(typed[:2] if typed else (-100000, 100000)))
            if typed:  # (user 2026-12-27 "they can type them in manually") a number box with its own limits, no slider
                box.setSingleStep(int(typed[2]) if len(typed) > 2 else 1)
            box.setValue(int(value))
            # (a typed box's 4th part: its widest likely number, so a big one fits as it's typed in)
            _snug_number(box, str(box.value()), *(str(typed[3]) for _ in typed[3:4]) if typed else ())
            with_commas(box, (getattr(self._cls, "units", None) or {}).get(key) or _label_unit(key))
            self.fields[key] = box
            return box
        if isinstance(default, float):
            box = _TidyNumber()
            box.setRange(-100000.0, 100000.0)
            box.setDecimals(2)
            box.setValue(float(value))
            _snug_number(box, box.textFromValue(box.value()))
            self.fields[key] = box
            return box
        if key not in self.short_text and (key in self.long_text or key in (
                "text", "css", "custom_look", "messages", "effects", "exercises")):
            edit = QPlainTextEdit(str(value))
            edit.setStyleSheet(FIELD_STYLE)
            edit.setFixedHeight(136 if key == "custom_look" else 110 if key in ("messages", "effects", "exercises") else 80)
            if key in self.placeholders:
                edit.setPlaceholderText(tr(self.placeholders[key]))
            if key == "custom_look":
                edit.setTabChangesFocus(True)  # Tab goes on to the next box, as everywhere else in the form
                edit.setPlaceholderText(tr("Extra rules on top of the choices above, one per line. For example:\n"
                                           "glow: 10 pink\nhide: date"))
            self.fields[key] = edit
            return edit
        if key in command_box.KEYS and isinstance(default, str):
            edit = command_box.CommandBox(str(value), default)
        else:
            edit = QLineEdit(str(value))
        edit.setStyleSheet(FIELD_STYLE)  # (user 2026-12-03) the mockup's dark field, bright bold words
        most = getattr(self, "longest", {}).get(key)
        if most:  # `longest`: {key: letters} a box takes no more than (words that must fit on a card)
            edit.setMaxLength(int(most))
        edit.setCursorPosition(0)  # a long line shows its start, not its end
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
        if key == "folder" or key.endswith("_folder"):  # (Petal 2026-12-23) never a blank box; (Mallow) own_folder too
            if key not in self.placeholders:
                edit.setPlaceholderText(tr("No Folder Yet"))
            edit.setCursorPosition(len(edit.text()))
            edit.setToolTip(edit.text())
            edit.textChanged.connect(edit.setToolTip)
            return self._with_button(edit, tr("Browse…"), lambda: self._pick_folder(edit))
        return edit

    @staticmethod
    def _with_button(edit: QLineEdit, text: str, slot) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(edit, 1)
        from sprigcast.app.card import browse_pill

        button = browse_pill(text) if text in ("Browse…", tr("Browse…")) else QPushButton(tt(text))
        if text not in ("Browse…", tr("Browse…")):
            button.setStyleSheet(theme.button_style(16, "7px 14px"))
        button.setAutoDefault(False)  # Enter means OK, not Pick… or Browse…
        button.clicked.connect(slot)
        layout.addWidget(button)
        return row

    def _slider_widths(self) -> tuple[int, int]:
        """(box width, unit width) shared by every slider row of this pop-up, so the boxes stand in one column."""
        if getattr(self, "_slider_w", None) is None:
            from PySide6.QtGui import QFont, QFontMetrics

            self._slider_boxes = []

            sliders = [r for k, r in self.ranges.items() if isinstance(self.defaults.get(k), (int, float))
                       and not isinstance(self.defaults.get(k), bool)]
            widest, tried = 0, set()
            for k, r in self.ranges.items():
                if r not in sliders:
                    continue
                least, most, step, _suffix = r
                alike = (isinstance(self.defaults.get(k), float), least, most, step)
                if alike in tried:  # (a box as wide as one measured already: Acorn Toss made 200 to learn 8 widths)
                    continue
                tried.add(alike)
                if isinstance(self.defaults.get(k), float):
                    probe, bar = _decimal_slider(float(least), float(least), least, most, step)
                    bar.deleteLater()
                else:
                    probe = _number(int(least), int(least), int(most))
                widest = max(widest, probe.width())
                probe.deleteLater()
            font = QFont(self.font())
            font.setWeight(QFont.Weight.Bold)
            metrics = QFontMetrics(font)
            units = [metrics.horizontalAdvance(tr(r[3].strip())) for r in sliders if r[3].strip()]
            # (Petal 12-25) no units on the page: no empty room after the boxes, so they end on the switches' edge
            self._slider_w = (widest, max(units) + 2 if units else 0)
        return self._slider_w

    def _color_row(self, edit: QLineEdit, optional: bool = False) -> QWidget:
        """(mockup 54) a colour as a raised pill: its round dot (click to pick) and its code to type or paste. One that
        may be left empty says None; right-click its dot for No Color.

        (user 2026-12-24 "yes", Petal 2026-12-22) the code always shows 6 digits (#rrggbb); a see-through colour
        says how solid it is in a small chip beside the code ("70%") instead of two more digits on the end. `edit`
        (the field Save reads) is kept hidden and holds the whole code, #rrggbbaa included; the shown box edits
        the 6 digits and keeps the see-through part as it was. Pasting 8 digits still works."""
        from sprigcast.app.color_picker import Swatch, color_of
        from sprigcast.app.press_room import give_room

        pill = QFrame()
        pill.setObjectName("colorPill")
        pill.setStyleSheet(COLOR_PILL_STYLE)
        pill.setFixedHeight(38)
        pill.setMinimumWidth(88)
        pill.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(pill)
        layout.setContentsMargins(8, 0, 6, 0)
        layout.setSpacing(6)
        swatch = Swatch(edit.text(), 22)
        give_room(swatch)
        swatch.setToolTip(tr("Pick a color"))
        swatch.clicked.connect(lambda: self._pick_color(edit))
        edit.textChanged.connect(lambda text: swatch.show_color(color_of(text) if text.strip() else QColor()))
        swatch.show_color(color_of(edit.text()) if edit.text().strip() else QColor())
        edit.setParent(pill)
        edit.hide()  # the whole code, for Save; the box below is what shows
        code = QLineEdit(_six_digits(edit.text()))
        code.setObjectName("colorCode")
        code.setAccessibleName(edit.accessibleName() or tr("Color code"))
        code.setMaxLength(9)  # "#" and 8 digits, when one is pasted whole
        code_font = QFont(code.font())
        code_font.setPixelSize(12)
        code_font.setWeight(QFont.Weight.Bold)
        code_width = QFontMetrics(code_font).horizontalAdvance("#DDDDDD") + 8
        code.setMinimumWidth(code_width)
        code.setCursorPosition(0)
        solid = QLabel()
        solid.setObjectName("seeThrough")
        solid.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # (Petal 2026-12-24) the quiet chip look in every theme: no fill, a hairline edge, the number in text colour
        solid.setStyleSheet(f"#seeThrough {{ background: transparent; color: {theme.TEXT}; border: 1px solid"
                            f" {theme.EDGE}; border-radius: 9px; font-size: 11px; font-weight: 800; padding: 0 6px; }}")
        solid.setToolTip(tr("How solid this color is (100% is not see-through). Click the dot to change it."))
        solid.setFixedSize(QFontMetrics(code_font).horizontalAdvance("100%") + 14, 20)

        def from_full(text: str) -> None:
            six = _six_digits(text)
            if code.text() != six and not code.hasFocus():
                code.setText(six)
                code.setCursorPosition(0)
            share = _solid_share(text)
            solid.setText(f"{share}%" if share is not None else "")
            if share is None or solid.parentWidget() is not None:  # (not in the pill yet: it shows with it)
                solid.setVisible(share is not None)

        def from_code(text: str) -> None:
            edit.setText(_with_alpha(text, edit.text()))

        edit.textChanged.connect(from_full)
        code.textEdited.connect(from_code)
        code.editingFinished.connect(lambda: from_full(edit.text()))
        from_full(edit.text())
        pill.setMinimumWidth(8 + 22 + 6 + code_width + 6 + solid.width() + 6 + 2)  # the chip never clips the code
        if optional:
            if not edit.placeholderText():  # (Alerts) an empty one can mean "the Text Style's", said by the plugin
                edit.setPlaceholderText(tr("None"))
            swatch.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

            def menu(pos, swatch=swatch, edit=edit) -> None:
                choices = V1Menu("", swatch)
                choices.addAction(tt("No Color")).triggered.connect(edit.clear)
                choices.exec(swatch.mapToGlobal(pos))

            swatch.customContextMenuRequested.connect(menu)
        code.setPlaceholderText(edit.placeholderText())
        layout.addWidget(swatch)
        layout.addWidget(code, 1)
        layout.addWidget(solid)
        return pill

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
            edit.setCursorPosition(len(path))  # the folder's own name shows

    def accept(self) -> None:
        for key, edit in self.secret_fields.items():
            save_secret(self.secrets[key], edit.text().strip())
        shown = getattr(self, "_shown_values", None) or self._opened_with  # what the form opened showing
        changed = sorted(k for k, v in self.values().items() if v != shown.get(k))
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
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, TimeBoxes, Choice)):
                out[key] = widget.value()
            elif isinstance(widget, QPlainTextEdit):
                out[key] = widget.toPlainText()
            elif hasattr(widget, "pick_value"):  # Shows In: the ticked blooms' keys
                out[key] = widget.pick_value()
            else:
                out[key] = widget.text()
        for key, value in getattr(self, "_lazy_values", {}).items():  # a card not made yet: as it was
            out.setdefault(key, value)
        if getattr(self, "extras", None) is not None:
            out["font_file"] = self.extras.font_file.path
        return out


def _reward_picks(cls: type | None, settings: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """{key: (platform, the reward id the drop-down shows)} for a plugin's `reward_picks`: the one saved, or (never
    saved) the one the plugin made before rewards were picked, so older setups open as they run."""
    out: dict[str, tuple[str, str]] = {}
    for key, (place, reward) in dict(getattr(cls, "reward_picks", None) or {}).items():
        value = settings.get(key)
        if value is None:
            try:
                held = reward() if callable(reward) else reward
            except Exception:  # noqa: BLE001 (a reward not made yet: nothing picked)
                held = None
            value = str(getattr(held, "id", "") or "")
            if not value and held is not None:
                value = str(getattr(held, "_old", None) or "")
                made_before = getattr(held, "_made_before", None)
                if not value and callable(made_before):
                    try:
                        value = str(made_before() or "")
                    except Exception:  # noqa: BLE001
                        value = ""
        out[key] = (place, str(value or ""))
    return out


def _reward_list(place: str) -> list[tuple[str, str]]:
    """A reward drop-down's list: None, then the rewards SprigCast can handle on that place (Tools > Chat > Rewards)."""
    from sprigcast import community

    choices = getattr(community, "reward_choices", None)
    listed = list(choices(place)) if choices is not None else [("", "None")]
    # (Poppy 12-27) the blank pick in the reader's language; the rewards are people's own titles, left as typed
    return [(key, tr(words) if key == "" else words) for key, words in listed]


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
