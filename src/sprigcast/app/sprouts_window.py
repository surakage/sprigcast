"""Tools → Sprouts (0.8): things that happen by themselves. A Sprout is When (a reward, a !command, a Super Chat, a
gift, going live...) + Do (steps in order: a flash, a sound, a bloom switch, words in chat...). The runner is
sprigcast/sprouts.py (Fir); the names it gives the window are in its docstrings.

Petal's mockups (petal/settings-07 sprouts-*, sproutwhen-*, sprouts-steps-*, sproutlive-*) are the layout only: the
window wears Settings' look (its side panel, cards, raised rows, the app's icon tiles and platform logos).

Everything saves by itself as it's changed; a Sprout with a problem (a command word another one uses) says so in its
header and isn't saved until it's fixed. Done closes. Light: nothing runs while it's open but one cheap timer that
reads sprouts.version, and the window is let go when it closes."""

from __future__ import annotations

import copy
import logging
from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast import sprouts
from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import CardDialog
from sprigcast.app.live_stage import Switch
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SIZE = (1240, 900)  # (a 1080p screen shows a whole Sprout; smaller ones get what fits)
SHORT_CHIPS_BELOW = 1180  # (Petal set 7) under this the Chat Command chip leaves out its points (its tooltip has all)
COMPACT_BELOW = 1000  # the left column folds to icon tiles (user 2026-12-19: small screens swap words for icons)
WATCH_MS = 700  # how often an open window looks at sprouts.version (one int: nothing else runs)
ROW_H = 52

GROUP_WORDS = {"viewers": "Viewers", "stream": "Stream", "community": "Community", "look": "Look", "show": "Show",
               "sound": "Sound"}
WHEN_ICONS = {"reward": ("star", "yellow"), "command": ("chat", "lime"), "money": ("counter", "rose"),
              "gift": ("star", "magenta"), "live": ("live", "rose"), "offline": ("power", "slate"),
              "bloom": ("bloom", "green"), "record": ("record", "amber"), "ad": ("adbreak", "red"),
              "every": ("clock", "amber"), "follow": ("people", "violet"), "sub": ("star", "violet"),
              "raid": ("people", "orange"), "first": ("chat", "lime"), "hype": ("target", "rose"),
              "clip": ("clip", "rose")}
STEP_ICONS = {"glide": ("redo", "teal"), "brightness": ("bulb", "yellow"),
              "blur": ("filters", "blue"), "pixelate": ("shapes", "blue"),
              "freeze": ("pause", "teal"), "spin": ("redo", "violet"), "flip": ("undo", "violet"),
              "shake": ("bars", "teal"), "tint": ("palette", "rose"), "picture": ("picture", "blue"),
              "video": ("film", "orange"), "text": ("type", "blue"), "leaf": ("eye", "teal"),
              "sound": ("sound", "orange"), "mute": ("mute", "slate"), "read": ("captions", "blue"),
              "volume": ("mixer", "orange"), "bloom": ("bloom", "green"), "clip": ("clip", "rose"),
              "say": ("chat", "lime"), "chat_mode": ("lock", "slate"), "live": ("live", "rose"),
              "record": ("record", "amber"), "shoutout": ("star", "lime"), "wait": ("stopwatch", "amber"),
              "lights": ("bulb", "amber"), "punishment": ("skull", "orange")}
SPROUT_ICONS = ("sprig", "star", "bulb", "sound", "chat", "live", "bloom", "palette", "people", "clock", "target",
                "film", "picture", "mute", "skull", "gamepad")

FIELD_WORDS = {"platform": "Place", "reward": "Reward", "word": "Command", "places": "Places",
               "who": "Who Can Use It", "cost": "Costs Points", "least": "At Least", "most": "At Most",
               "gift": "Gift", "bloom": "Bloom", "state": "When It", "minutes": "Every", "what": "Which",
               "on": "Change", "in": "Only In", "for_s": "For", "soft": "Softer Flashes", "size": "Size",
               "speed": "Speed", "how": "Which Way", "strength": "Strength", "color": "Color", "item": "Sprig",
               "words": "Words", "show": "Show It", "where": "Goes To", "x": "Right By", "y": "Down By", "turn": "Turn",
               "easing": "Easing", "wait": "Next Step Waits", "side": "From", "sound": "Sound", "muted": "Muted", "db": "Volume",
               "mode": "Mode", "turn_on": "Turn It On", "amount": "Amount", "go": "Do", "name": "Punishment",
               "seconds": "Wait"}
CHOICE_WORDS = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok",
                "everyone": "Everyone", "subscribers": "Subscribers", "vips": "VIPs", "moderators": "Mods",
                "starts": "Starts", "stops": "Stops", "ends": "Ends", "any": "Any", "sub": "Sub",
                "resub": "Resub", "gift": "Gift Sub", "sideways": "Sideways", "upside_down": "Upside Down",
                "both": "Both", "light": "Light", "medium": "Medium", "strong": "Strong",
                "shield": "Shield Mode", "slow": "Slow Mode", "followers": "Followers Only",
                "emote": "Emote Only", "subs": "Subscribers Only", "live": "Go Live", "end": "End the Stream",
                "start": "Start", "stop": "Stop", "stay": "Where It Is", "by": "By Some Pixels", "center": "Center",
                "left": "Left", "right": "Right", "top": "Top", "bottom": "Bottom", "top_left": "Top Left",
                "top_right": "Top Right", "bottom_left": "Bottom Left", "bottom_right": "Bottom Right",
                "off_left": "Off the Left", "off_right": "Off the Right", "off_top": "Off the Top",
                "off_bottom": "Off the Bottom", "at": "A Spot (%)", "home": "Back Where It Was", "smooth": "Smooth",
                "ease_out": "Ease Out", "ease_in": "Ease In", "linear": "Linear", "back": "Back",
                "bounce": "Bounce", "elastic": "Elastic", "own": "Its Own Way", "fade": "Fade", "slide": "Slide",
                "swipe": "Swipe", "up": "Top", "down": "Bottom"}
UNITS = {"for_s": "sec", "seconds": "sec", "minutes": "min", "size": "px", "db": "dB", "strength": "%"}
FILL_INS = "Fill-ins: {user} {amount} {what} {message}"
# (Petal's mock: Ready-Made) a start for the usual ones; each is made as a new Sprout of your own, to finish there
READY = (
    ("Flash Bang", "bulb", [], [{"kind": "brightness", "for_s": 3, "soft": True}]),
    ("Upside Down", "undo", [], [{"kind": "flip", "how": "upside_down", "for_s": 10}]),
    ("Mute Mic 10 s", "mute", [], [{"kind": "mute", "muted": True, "for_s": 10}]),
    ("Hydrate!", "clock", [{"kind": "every", "minutes": 30}],
     [{"kind": "say", "words": "Water break! Time for a sip 🌿"}]),
)


def _tile(name: str, colour: str, size: int = 26) -> QIcon:
    return icons.tile_icon(name, colour, size=size)


def _words(value: Any) -> str:
    return tr(CHOICE_WORDS.get(str(value), str(value)))


def _seconds_words(seconds: float) -> str:
    """3 sec, 5 min, 1 min 30 sec, 2 h."""
    if seconds < 60 or seconds != int(seconds):
        return f"{_number(seconds)} {tr('sec')}"
    whole = int(seconds)
    if whole % 3600 == 0:
        return f"{whole // 3600} {tr('h')}"
    minutes, rest = divmod(whole, 60)
    return f"{minutes} {tr('min')}" + (f" {rest} {tr('sec')}" if rest else "")


def _number(value: float) -> str:
    """No ".0". (No thousands comma: these go in boxes too, user 2026-12-06.)"""
    return str(int(value)) if float(value) == int(value) else f"{value:g}"


def _count(value: float) -> str:
    """A count in words on a label: 2,500 (Petal 12-23: labels have the comma, only number boxes don't)."""
    return f"{int(value):,}" if float(value) == int(value) else f"{value:,g}"


# The garden's names, for the boxes that hold an id -----------------------------------------------------------

class Garden:
    """What a Sprout's steps can pick from: the open garden's leaves, sprigs, blooms and sounds."""

    def __init__(self, collection=None):
        from sprigcast.core.scene import SOUND_KINDS

        sources = list(getattr(collection, "sources", None) or [])
        scenes = list(getattr(collection, "scenes", None) or [])
        self.leaves = [(s.id, s.name) for s in sources if s.kind not in SOUND_KINDS and s.kind != "scene"]
        self.sounds = [(s.id, s.name) for s in sources if s.kind in SOUND_KINDS or s.kind == "media"]
        self.media = [(s.id, s.name) for s in sources if s.kind == "media"]
        self.pictures = [(s.id, s.name) for s in sources if s.kind in ("image", "slideshow", "gif")]
        self.texts = [(s.id, s.name) for s in sources if s.kind.startswith("text")]
        self.sprigs = [(s.id, s.name) for s in scenes if s.kind == "part" and not s.shape_of]
        self.blooms = [(s.id, s.name) for s in scenes if s.kind == "show"]
        self.screens = [s.id for k in ("game_capture", "display_capture", "window_capture", "camera")
                        for s in sources if s.kind == k]  # what a look is usually for, best first
        self.mics = [s.id for s in sources if s.kind == "audio_input"]
        self._names = {i: n for group in (self.leaves, self.sounds, self.sprigs, self.blooms) for i, n in group}

    def name(self, item_id: str) -> str:
        return self._names.get(item_id, "")

    def items_for(self, kind: str, field: str) -> list[tuple[str, str]]:
        if field == "bloom":
            return self.blooms
        if field == "sound":
            return self.media if kind == "sound" else self.sounds
        if field == "in":
            return self.blooms + self.sprigs
        if field == "item":
            # (none yet: "Nothing to pick", never a camera offered as a picture or a text)
            return {"picture": self.pictures, "video": self.media, "text": self.texts}.get(kind, self.leaves)
        return []


# What a When or a step says in one line -----------------------------------------------------------------------

def _places_words(places: list[str], every: tuple) -> str:
    if not places:
        return ""
    if set(places) >= set(every):
        return tr("All Places")
    return " + ".join(_words(p) for p in places)


def summary(row: dict[str, Any], garden: Garden, step: bool = True) -> tuple[str, bool]:
    """The line beside a step (or on a When's chip), and whether something still has to be picked."""
    kind = row.get("kind", "")
    if kind == "lights":
        return _lights_summary(row), False
    fields = (sprouts.STEPS if step else sprouts.WHENS)[kind][2]
    parts: list[str] = []
    missing = False
    for name, (ftype, _default, *rest) in fields.items():
        value = row.get(name)
        if name == "on_kind":
            continue
        if name in ("on", "item", "sound") or (name == "bloom" and step):
            label = garden.name(str(value or ""))
            if not label:
                missing = True
                label = tr("Pick a {what}", what=tr(FIELD_WORDS.get(name, name) if name != "on" else "Sprig"))
            parts.append(label)
        elif name == "in":
            if value:
                parts.append(tr("In {name}", name=garden.name(str(value)) or tr("a Gone Bloom")))
        elif name == "bloom":  # a When: any bloom, or that one
            parts.append(garden.name(str(value or "")) or tr("Any Bloom"))
        elif name == "reward":
            parts.append(_reward_words(row.get("platform", "twitch"), str(value or "")))
            missing = missing or not value
        elif name == "word":
            parts.append(f"!{value}" if value else tr("Pick a Word"))
            missing = missing or not value
        elif ftype == "places":
            words = _places_words(list(value or []), rest[0])
            if words:
                parts.append(words)
        elif ftype == "pick":
            if name == "platform":
                continue  # its logo is on the chip
            if not (name == "what" and value == "any"):
                parts.append(_words(value))
        elif ftype == "flag":
            on_words = {"soft": ("Softer Flashes", ""), "show": ("Show", "Hide"), "muted": ("Muted", "Unmuted"),
                        "turn_on": ("On", "Off")}.get(name, (FIELD_WORDS.get(name, name), ""))
            word = on_words[0] if value else on_words[1]
            if word:
                parts.append(tr(word))
        elif ftype == "color":
            parts.append(str(value).upper())
        elif ftype == "num":
            number = float(value or 0)
            if name in ("for_s",) and number == 0:
                parts.append(tr("Stays"))
            elif name in ("for_s", "seconds"):
                parts.append(_seconds_words(number))
            elif name in ("cost", "least", "most", "amount") and number == 0:
                continue
            elif name == "cost":
                parts.append(tr("{n} Points", n=_count(number)))
            elif name in ("least", "most"):
                parts.append(tr("At Least {n}" if name == "least" else "At Most {n}", n=_count(number)))
            elif name == "amount":
                unit = "sec" if row.get("mode") == "slow" else "min" if row.get("mode") == "followers" else ""
                if unit:
                    parts.append(f"{_number(number)} {tr(unit)}")
            elif name == "speed":
                parts.append(f"{_number(number)}×")
            elif name == "minutes":
                parts.append(tr("Every {n} min", n=_number(number)))
            else:
                unit = UNITS.get(name, "")
                parts.append(f"{_number(number)} {tr(unit)}".strip())
        elif ftype == "text":
            if value:
                parts.append(str(value))
            elif name == "who":  # Shoutout: left empty it's for the viewer
                parts.append(tr("Who Set It Off"))
            elif name in ("words", "name"):
                missing = True
                parts.append(tr("Add the Words") if name == "words" else tr("Pick a Name"))
    if kind == "chat_mode":
        parts.append("Twitch")  # (Fir) no other place lets apps change chat modes
    return " · ".join(p for p in parts if p), missing


def _reward_words(platform: str, reward_id: str) -> str:
    """The picked reward's name and cost, as Tools › Rewards read them last (nothing is asked of Twitch here)."""
    if not reward_id:
        return tr("Pick a Reward")
    from sprigcast import sprout_rewards

    found = next((r for r in sprout_rewards.picker(platform) if r["id"] == reward_id), None)
    if found is None:
        return tr("A Reward")  # its list isn't read yet this run
    return f"{found['title']} · {tr('{n} Points', n=_count(found['cost']))}"


def _lights_summary(row: dict[str, Any]) -> str:
    from sprigcast import key_lights

    picked = row.get("lights") or []
    names = [x.name for x in key_lights.lights() if x.id in picked] if picked else []
    parts = [", ".join(names) if names else tr("All Lights"), tr("On") if row.get("on", True) else tr("Off")]
    if row.get("on", True):
        if row.get("color"):
            parts.append(str(row["color"]).upper())
        elif row.get("kelvin"):
            parts.append(f"{int(row['kelvin'])} K")
        if row.get("brightness"):
            parts.append(f"{int(row['brightness'])}%")
    seconds = float(row.get("for_s") or 0)
    parts.append(tr("Stays") if seconds == 0 else _seconds_words(seconds))
    return " · ".join(parts)


def result_words(sprout: dict[str, Any], result: dict[str, Any]) -> str:
    """What came of Try It, in plain words ("" when it was stopped by hand)."""
    names = [tr(sprouts.STEPS[s["kind"]][0]) for s in sprout["do"]]
    if result["stopped"]:
        return ""
    at = result["step"]
    if 0 <= at < len(names):
        return tr("Step {n}, {step}, didn't work: {why}", n=at + 1, step=names[at], why=tr(result["problem"]))
    left = [n for n in result["skipped"] if n < len(names)]
    quiet = list(dict.fromkeys(names[n] for n in left if sprouts.is_quiet(sprout["do"][n])))
    cant = list(dict.fromkeys(names[n] for n in left if not sprouts.is_quiet(sprout["do"][n])))
    if cant:
        return tr("Can't run here yet: {steps}", steps=", ".join(cant))
    if quiet:
        return tr("Tried. Left out, as viewers would see it: {steps}", steps=", ".join(quiet))
    return ""


# The two pickers: Add a When, Add a Step ------------------------------------------------------------------------

class Picker(QFrame):
    """A pop-up of grouped columns (Petal's sproutwhen / sprouts-steps). picked(kind)."""

    picked = Signal(str)

    def __init__(self, title: str, table: dict, icons_of: dict, hide: tuple = (), parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("sproutPicker")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # (0.8 flat, Petal set 15) one panel and its edge: the title over a hairline, each group a column between
        # hairlines, its Title Case name over one more; the kinds lie flat, lit on hover
        self.setStyleSheet(
            f"#sproutPicker {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
            " border-radius: 14px; }"
            f"#sproutPicker QLabel#pickTitle {{ color: {theme.TEXT_BRIGHT}; font-size: 18px; font-weight: 900;"
            f" background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " padding: 14px 20px 12px 20px; }"
            f"#sproutPicker QLabel#pickGroup {{ color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 800;"
            f" background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " padding: 10px 16px 8px 16px; }"
            f"#sproutPicker QWidget#pickColumn {{ background: transparent; border: none;"
            f" border-right: 1px solid {theme.PANE_LINE}; }}"
            f"#sproutPicker QWidget#pickColumnLast {{ background: transparent; border: none; }}"
            f"#sproutPicker QPushButton {{ text-align: left; color: {theme.TEXT_BRIGHT}; font-size: 15px;"
            " font-weight: 700; background: transparent; border: none; border-radius: 10px;"
            " padding: 6px 10px 6px 6px; }"
            f"#sproutPicker QPushButton:hover {{ background: {theme.RAISED}; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(1, 1, 1, 1)  # the column lines run to the panel's edge
        box.setSpacing(0)
        heading = QLabel(tt(title))
        heading.setObjectName("pickTitle")
        box.addWidget(heading)
        columns = QHBoxLayout()
        columns.setSpacing(0)
        box.addLayout(columns)
        self.buttons: dict[str, QPushButton] = {}
        groups: list[str] = []
        for kind, (_label, group, _fields) in table.items():
            if group not in groups:
                groups.append(group)
        for column, group in enumerate(groups):
            holder = QWidget()
            holder.setObjectName("pickColumnLast" if column == len(groups) - 1 else "pickColumn")
            holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            grid = QVBoxLayout(holder)
            grid.setContentsMargins(0, 0, 1, 0)
            grid.setSpacing(2)
            columns.addWidget(holder, 1)
            name = QLabel(tt(GROUP_WORDS[group]))
            name.setObjectName("pickGroup")
            grid.addWidget(name)
            grid.addSpacing(6)
            for kind, (label, in_group, _fields) in table.items():
                if in_group != group or kind in hide:
                    continue
                button = QPushButton(tr(label))
                icon, colour = icons_of.get(kind, ("sprig", "green"))
                button.setIcon(_tile(icon, colour, 26))
                button.setIconSize(QSize(26, 26))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _c=False, k=kind: self._pick(k))
                line = QHBoxLayout()
                line.setContentsMargins(10, 0, 10, 0)
                line.addWidget(button)
                grid.addLayout(line)
                self.buttons[kind] = button
            grid.addStretch(1)
            grid.addSpacing(8)  # the same room under the last row as over the first

    def _pick(self, kind: str) -> None:
        self.close()
        self.picked.emit(kind)

    def show_under(self, anchor: QWidget) -> None:
        self.adjustSize()
        at = anchor.mapToGlobal(QPoint(anchor.width() - self.width(), anchor.height() + 6))
        screen = anchor.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            room = screen.availableGeometry()
            at.setX(max(room.left() + 8, min(at.x(), room.right() - self.width() - 8)))
            if at.y() + self.height() > room.bottom() - 8:
                at.setY(max(room.top() + 8, anchor.mapToGlobal(QPoint(0, 0)).y() - self.height() - 6))
        self.move(at)
        self.show()


# One When or step's settings, in a pop-up -----------------------------------------------------------------------

class _LinedForm(QWidget):
    """(0.8 flat) a form whose rows sit between hairlines that run edge to edge."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        layout = self.layout()
        if not isinstance(layout, QFormLayout):
            return
        bottoms = []
        for r in range(layout.rowCount()):
            if not layout.isRowVisible(r):
                continue
            item = layout.itemAt(r, QFormLayout.ItemRole.FieldRole) or layout.itemAt(
                r, QFormLayout.ItemRole.SpanningRole)
            if item is not None:
                bottoms.append(item.geometry().bottom())
        p = QPainter(self)
        p.setPen(QColor(theme.PANE_LINE))
        half = layout.verticalSpacing() // 2
        for y in bottoms[:-1]:
            p.drawLine(0, y + half + 1, self.width(), y + half + 1)
        p.end()


class EditCard(CardDialog):
    """A When's or a step's own boxes, made from its fields (sprouts.WHENS / STEPS). values() after Save."""

    def __init__(self, row: dict[str, Any], garden: Garden, step: bool, new: bool = False,
                 parent: QWidget | None = None):
        table = sprouts.STEPS if step else sprouts.WHENS
        label, _group, fields = table[row["kind"]]
        super().__init__(label, parent, width=520)
        # (Petal 12-23) its own coloured tile before the title, as its row has; no ✕: Cancel is there.
        # (0.8 flat, Petal set 15) the head bar over a hairline, the boxes as lined rows, the foot bar
        self.flat_shell((STEP_ICONS if step else WHEN_ICONS).get(row["kind"], ("sprig", "green")))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.row, self.garden, self.step, self.removed = copy.deepcopy(row), garden, step, False
        self.reads: dict[str, Any] = {}  # field -> a function that reads its box
        self.check = None  # the window's own look at the When or step: "" or what's wrong, asked before Save
        lined = _LinedForm()
        form = self.form = QFormLayout(lined)
        form.setContentsMargins(20, 10, 20, 10)
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(20)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.body.addWidget(lined)
        if row["kind"] == "lights":
            self._lights_boxes()
        else:
            for name, spec in fields.items():
                if name in ("on_kind", "more"):  # (a command's other words: the new page)
                    continue
                self._box(name, spec)
        note = self._note()
        if note:
            hint = QLabel(note)
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {theme.LABEL}; background: transparent; border: none;"
                               f" border-top: 1px solid {theme.PANE_LINE}; padding: 10px 20px 12px 20px;")
            self.body.addWidget(hint)
        self.wrong = QLabel()
        self.wrong.setWordWrap(True)
        self.wrong.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; background: transparent; border: none;"
                                 f" border-top: 1px solid {theme.PANE_LINE}; padding: 10px 20px 12px 20px;")
        self.wrong.hide()
        self.body.addWidget(self.wrong)
        self._amount_row()
        self.save_button = self.add_buttons("Add" if new else "Save")
        if not new:  # Remove at the foot bar's left, Cancel and Save at its right
            remove = QPushButton(tt("Remove"))
            from sprigcast.app.message import DANGER_PILL

            remove.setStyleSheet(DANGER_PILL)  # the foot bar's pill size, red
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.setAutoDefault(False)
            remove.clicked.connect(self._remove)
            self.button_row.insertWidget(0, remove)
        self.foot_edge(20)
        for r in range(form.rowCount()):  # each name level with the middle of its box, not its top
            name = form.itemAt(r, QFormLayout.ItemRole.LabelRole)
            field = form.itemAt(r, QFormLayout.ItemRole.FieldRole)
            if name is not None and field is not None and isinstance(name.widget(), QLabel):
                name.widget().setMinimumHeight(field.sizeHint().height())
                name.widget().setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def _note(self) -> str:
        kind = self.row["kind"]
        if self.step and kind == "say":
            return tr(FILL_INS) + "\n" + tr("No place picked: where it was set off, or everywhere you're live.")
        if self.step and kind in ("read", "text"):
            return tr(FILL_INS)
        if self.step and kind == "live":
            return tr("Only when you, a mod or a Stream When starts this Sprout.")
        if self.step and kind in sprouts.NOT_TRIED:
            return tr("Try It leaves this step out.")
        if not self.step and kind == "reward":
            return tr("Pick one of SprigCast's own rewards (Tools › Rewards). Its points go back when it can't run.")
        return ""

    def _label(self, name: str) -> str:
        return tr(FIELD_WORDS.get(name, name))

    def _box(self, name: str, spec: tuple) -> None:
        ftype, default, *rest = spec
        value = self.row.get(name, default)
        kind = self.row["kind"]
        if name == "on":
            box = QComboBox()
            for item_id, item_name in self.garden.leaves:
                box.addItem(item_name, ("source", item_id))
            for item_id, item_name in self.garden.sprigs:
                box.addItem(tr("Sprig: {name}", name=item_name), ("sprig", item_id))
            # (findData can't compare tuples)
            at = next((i for i in range(box.count()) if tuple(box.itemData(i)) == (
                self.row.get("on_kind", "source"), value)), -1)
            if box.count() == 0:
                box.addItem(tr("No sprigs in this garden yet"), ("source", ""))
            elif at < 0 and box.count() > 1:  # none picked, or it's gone from the garden: never another one instead
                box.insertItem(0, tr("Pick a {what}", what=tr("Sprig")), ("source", ""))
            box.setCurrentIndex(max(0, at))

            def read_on() -> None:
                kind_and_id = box.currentData() or ("source", "")
                self.row["on_kind"], self.row["on"] = kind_and_id
            self.reads[name] = read_on
            self.form.addRow(self._label(name), box)
            return
        if name in ("item", "sound", "in", "bloom") and (self.step or name == "bloom"):
            box = QComboBox()
            if name == "in":
                box.addItem(tr("The Bloom on Air") if kind in ("picture", "video", "text", "leaf")
                            else tr("Everywhere"), "")
            if name == "bloom" and not self.step:
                box.addItem(tr("Any Bloom"), "")
            for item_id, item_name in self.garden.items_for(kind, name):
                box.addItem(item_name, item_id)
            at = box.findData(value)
            if box.count() == 0:
                box.addItem(tr("Nothing to pick in this garden yet"), "")
            elif at < 0 and (value or box.count() > 1):  # none picked, or it's gone: never another one instead
                box.insertItem(0, tr("Pick a {what}", what=self._label(name)), "")
            box.setCurrentIndex(max(0, at))
            self.reads[name] = lambda b=box, n=name: self.row.__setitem__(n, b.currentData() or "")
            self.form.addRow(self._label(name), box)
            return
        if name == "reward":
            self._reward_box(value)
            return
        if ftype == "text":
            box = QLineEdit(str(value or ""))
            box.setMaxLength(rest[0])
            if name == "word":
                box.setPlaceholderText("flash")
            elif name == "who":
                box.setPlaceholderText(tr("Who Set It Off"))
            elif name == "gift":
                box.setPlaceholderText(tr("Any"))
            self.reads[name] = lambda b=box, n=name: self.row.__setitem__(n, b.text())
            self.form.addRow(self._label(name), box)
        elif ftype == "num":
            whole = all(float(x) == int(x) for x in (default, rest[0], rest[1])) and name not in ("speed", "for_s")
            box = QSpinBox() if whole else QDoubleSpinBox()
            if not whole:
                box.setDecimals(1)
                box.setSingleStep(0.5)
            box.setRange(rest[0], rest[1])
            box.setGroupSeparatorShown(False)  # (user 2026-12-06) no thousands comma
            box.setValue(value)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if name == "for_s" and rest[0] == 0:
                box.setSpecialValueText(tr("Stays"))
            if name in ("cost", "least", "most") and rest[0] == 0:
                box.setSpecialValueText(tr("Any") if name != "cost" else tr("Free"))
            from sprigcast.app.card import snug_number

            snug_number(box, max(box.textFromValue(rest[1]), box.specialValueText(), key=len))  # (Petal) snug
            self.reads[name] = lambda b=box, n=name: self.row.__setitem__(n, b.value())
            line = QHBoxLayout()
            line.setSpacing(8)
            line.addWidget(box)
            unit = {"sec": "s"}.get(UNITS.get(name, ""), UNITS.get(name, ""))
            if name == "amount":
                self._amount_unit, self._amount_line = QLabel(), line
                line.addWidget(self._amount_unit)
            elif unit:  # the unit outside the box (Petal 12-23)
                line.addWidget(QLabel(tr(unit)))
            line.addStretch(1)
            self.form.addRow(self._label(name), line)
            if name == "amount":
                self._amount = box
        elif ftype == "pick":
            box = QComboBox()
            for choice in rest[0]:
                box.addItem(_words(choice), choice)
            box.setCurrentIndex(max(0, box.findData(value)))
            self.reads[name] = lambda b=box, n=name: self.row.__setitem__(n, b.currentData())
            self.form.addRow(self._label(name), box)
            if name == "mode":
                self._mode = box
            elif name == "platform" and kind == "reward":  # the other place's own rewards
                box.currentIndexChanged.connect(lambda _i, b=box: self._fill_rewards(b.currentData()))
        elif ftype == "flag":
            box = Switch()
            box.setChecked(bool(value))
            self.reads[name] = lambda b=box, n=name: self.row.__setitem__(n, b.isChecked())
            self.form.addRow(self._label(name), box)
        elif ftype == "color":
            box = QPushButton()
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            box.setAutoDefault(False)
            box.setMaximumWidth(140)
            self.row[name] = str(value or default)
            self._show_colour(box, self.row[name])
            box.clicked.connect(lambda _c=False, b=box, n=name: self._pick_colour(b, n))
            self.form.addRow(self._label(name), box)
        elif ftype == "places":
            self._places_box(name, list(value or []), rest[0])

    def _places_box(self, name: str, value: list[str], every: tuple) -> None:
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        chips = []
        for place in every:
            chip = QPushButton()
            chip.setCheckable(True)
            chip.setChecked(place in value)
            chip.setIcon(QIcon(platform_logos.tile(place, 22)))
            chip.setIconSize(QSize(22, 22))
            chip.setToolTip(_words(place))
            chip.setAccessibleName(_words(place))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setStyleSheet(theme.SMALL_PILL_STYLE + theme.pick_checked("QPushButton"))
            line.addWidget(chip)
            chips.append((place, chip))
        line.addStretch(1)
        self.reads[name] = lambda: self.row.__setitem__(name, [p for p, c in chips if c.isChecked()])
        self.form.addRow(self._label(name), row)

    def _reward_box(self, value: str) -> None:
        self._rewards = QComboBox()
        self._fill_rewards(self.row.get("platform", "twitch"), value)
        self.reads["reward"] = lambda: self.row.__setitem__("reward", self._rewards.currentData() or "")
        self.form.addRow(self._label("reward"), self._rewards)

    def _fill_rewards(self, platform: str, value: str = "") -> None:
        from sprigcast import sprout_rewards

        box = self._rewards
        box.clear()
        rows = sprout_rewards.picker(platform)
        if not any(r["id"] == value for r in rows):
            box.addItem(tr("Pick a Reward") if rows else tr("No rewards read yet: sign in, or open Tools › Rewards"),
                        value)  # (its list isn't read yet: the one picked before is kept)
        for reward in rows:
            words = f"{reward['title']} · {tr('{n} Points', n=reward['cost'])}"
            if reward["tag"]:
                words += f" · {tr(reward['tag'])}"
            box.addItem(words, reward["id"])
            if not reward["usable"]:
                model_row = box.model().item(box.count() - 1)
                model_row.setEnabled(False)
                model_row.setToolTip(tr(reward["why"]))
        box.setCurrentIndex(max(0, box.findData(value)))

    def _show_colour(self, box: QPushButton, colour: str) -> None:
        dark = QColor(colour).lightness() < 140
        box.setText(colour.upper())
        box.setStyleSheet(f"QPushButton {{ background: {colour}; color: {'#ffffff' if dark else '#101010'};"
                          f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; padding: 8px 14px;"
                          " font-weight: 700; }")

    def _pick_colour(self, box: QPushButton, name: str) -> None:
        from sprigcast.app.color_picker import pick_color

        picked = pick_color(self.row[name], self, alpha=False)
        if picked.isValid():
            self.row[name] = picked.name()
            self._show_colour(box, self.row[name])

    def accept(self) -> None:
        """Save: a When or step with something wrong stays open and says so, with what was typed still there."""
        if not self.removed and self.check is not None:
            wrong = self.check(self.values())
            self.wrong.setText(wrong)
            self.wrong.setVisible(bool(wrong))
            if wrong:
                return
        super().accept()

    def _amount_row(self) -> None:
        """Chat Mode: the amount is seconds for Slow Mode and minutes for Followers Only, and nothing for the rest."""
        mode, amount = getattr(self, "_mode", None), getattr(self, "_amount", None)
        if mode is None or amount is None:
            return

        def fit() -> None:
            which = mode.currentData()
            self.form.setRowVisible(self._amount_line, which in ("slow", "followers"))
            self._amount_unit.setText(tr("s") if which == "slow" else tr("min"))
        mode.currentIndexChanged.connect(lambda _i: fit())
        fit()

    def _lights_boxes(self) -> None:
        from sprigcast import key_lights, light_steps

        row = {**light_steps.DEFAULTS, **self.row}
        lights = key_lights.lights()
        picks = QWidget()
        line = QHBoxLayout(picks)
        line.setContentsMargins(0, 0, 0, 0)
        chips = []
        for light in lights:
            chip = QPushButton(light.name)
            chip.setCheckable(True)
            chip.setChecked(light.id in (row["lights"] or []))
            chip.setStyleSheet(theme.SMALL_PILL_STYLE + theme.pick_checked("QPushButton"))
            line.addWidget(chip)
            chips.append((light.id, chip))
        line.addStretch(1)
        picks.setToolTip(tr("None picked: every light"))
        on = Switch()
        on.setChecked(bool(row["on"]))
        bright = QSpinBox()
        bright.setRange(1, 100)
        bright.setSuffix(" %")
        bright.setValue(int(row["brightness"] or 100))
        warm = QSpinBox()
        warm.setRange(0, 10000)
        warm.setSingleStep(100)
        warm.setSpecialValueText(tr("As It Is"))
        warm.setSuffix(" K")
        warm.setGroupSeparatorShown(False)
        warm.setValue(int(row["kelvin"] or 0))
        colour = QLineEdit(str(row["color"] or ""))
        colour.setPlaceholderText("#ffffff")
        colour.setMaximumWidth(140)
        seconds = QDoubleSpinBox()
        seconds.setRange(0, light_steps.LONGEST_S)
        seconds.setDecimals(1)
        seconds.setSuffix(f" {tr('sec')}")
        seconds.setSpecialValueText(tr("Stays"))
        seconds.setValue(float(row["for_s"]))
        self.form.addRow(tr("Lights"), picks)
        self.form.addRow(tr("On"), on)
        self.form.addRow(tr("Brightness"), bright)
        self.form.addRow(tr("Temperature"), warm)
        self.form.addRow(tr("Color"), colour)
        self.form.addRow(tr("For"), seconds)

        def colour_shown() -> None:
            self.form.setRowVisible(colour, light_steps.shows_color([i for i, c in chips if c.isChecked()]))
        for _i, chip in chips:
            chip.toggled.connect(lambda _on: colour_shown())
        colour_shown()

        def read() -> None:
            kelvin = warm.value()
            self.row.update({"lights": [i for i, c in chips if c.isChecked()], "on": on.isChecked(),
                             "brightness": bright.value(), "kelvin": kelvin if kelvin >= 1000 else None,
                             "color": colour.text().strip() if self.form.isRowVisible(colour) else "",
                             "for_s": seconds.value()})
        self.reads["lights"] = read

    def _remove(self) -> None:
        self.removed = True
        self.accept()

    def values(self) -> dict[str, Any] | None:
        """The When or step as saved (cleaned), or None when Remove was pressed."""
        if self.removed:
            return None
        for read in self.reads.values():
            read()
        cleaned = (sprouts.clean_step if self.step else sprouts.clean_when)(self.row)
        return cleaned or self.row


# The rows ------------------------------------------------------------------------------------------------------

class StepRow(QFrame):
    """One step: grip, its tile, name, what it does, and ··· (or Needs <plugin> with Add Plugin)."""

    edit = Signal(object)
    menu = Signal(object, QPoint)
    add_plugin = Signal(str)
    dragged = Signal(object, int)  # this row, the y it's at in the Do card
    dropped = Signal(object)

    def __init__(self, step: dict[str, Any], garden: Garden, needs: str = ""):
        super().__init__()
        self.setObjectName("setRow")
        self.step = step
        self.setMinimumHeight(ROW_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        line = QHBoxLayout(self)
        line.setContentsMargins(12, 6, 14, 6)
        line.setSpacing(12)
        grip = self.grip = QLabel()
        grip.setPixmap(icons.icon("grip", theme.LABEL, 18).pixmap(18, 18))
        grip.setToolTip(tr("Drag to move"))
        grip.setCursor(Qt.CursorShape.OpenHandCursor)
        grip.setStyleSheet("background: transparent; border: none;")
        line.addWidget(grip)
        tile = QLabel()
        icon, colour = STEP_ICONS.get(step["kind"], ("sprig", "green"))
        tile.setPixmap(_tile(icon, colour, 28).pixmap(QSize(28, 28)))
        tile.setStyleSheet("background: transparent; border: none;")
        line.addWidget(tile)
        name = QLabel(tr(sprouts.STEPS[step["kind"]][0]))
        name.setObjectName("setRowName")
        name.setMinimumWidth(150)
        line.addWidget(name)
        said, missing = summary(step, garden)
        words = self.words = QLabel()
        words.setObjectName("stepWords")
        words.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._said = tr("Needs {plugin}", plugin=needs) if needs else said
        words.setToolTip(self._said)
        words.setProperty("missing", "true" if (missing or needs) else "false")
        words.setStyleSheet(f"QLabel#stepWords {{ color: {theme.TEXT}; font-weight: 600; background: transparent;"
                            f" border: none; }} QLabel#stepWords[missing=\"true\"] {{ color: {theme.LABEL}; }}")
        line.addWidget(words, 1)
        if needs:
            from sprigcast.app import card

            add = QPushButton(tt("Add Plugin"))
            add.setStyleSheet(card.BAR_BUTTON + theme.SAVE_COLORS)
            add.setFixedHeight(28)
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            add.clicked.connect(lambda: self.add_plugin.emit(needs))
            line.addWidget(add)
        more = self.more = QPushButton()
        more.setIcon(icons.icon("menu", theme.TEXT, 18))
        more.setToolTip(tr("More"))
        more.setAccessibleName(tr("More"))
        more.setFixedSize(32, 32)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 16px; }}"
                           f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}")
        more.clicked.connect(lambda: self.menu.emit(self, more.mapToGlobal(QPoint(0, more.height()))))
        line.addWidget(more)
        self._press: QPoint | None = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.words.setText(self.words.fontMetrics().elidedText(self._said, Qt.TextElideMode.ElideRight,
                                                               max(20, self.words.width())))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
            self._dragging = self.grip.geometry().contains(self._press)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press is not None and getattr(self, "_dragging", False):
            self.dragged.emit(self, self.mapToParent(event.position().toPoint()).y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        pressed, self._press = self._press, None
        if pressed is not None and event.button() == Qt.MouseButton.LeftButton:
            if getattr(self, "_dragging", False):
                self.dropped.emit(self)
            elif self.rect().contains(event.position().toPoint()):
                self.edit.emit(self)
        self._dragging = False
        super().mouseReleaseEvent(event)


class Card(QFrame):
    """(0.8 flat, Petal set 7) a section with no card: its title on a tinted bar edge to edge, a short hint and its
    button riding in the bar, its contents under it. With no title: a plain band on the pane."""

    def __init__(self, title: str = "", button: QPushButton | None = None, hint: str = "",
                 margins: tuple = (20, 12, 20, 14)):
        from sprigcast.app import card

        super().__init__()
        self.setObjectName("sproutCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        if title:
            frame, self.box = card.flat_section(title, 10, margins)
            self.bar = frame.bar
            row = card.flat_bar_row(frame)
            if hint:
                note = self.hint = QLabel(tr(hint))
                note.setObjectName("sproutHint")
                row.addWidget(note)
            row.addStretch(1)
            if button is not None:
                button.setStyleSheet(card.BAR_BUTTON + theme.SAVE_COLORS)
                button.setFixedHeight(28)
                row.addWidget(button)
            outer.addWidget(frame)
        else:
            self.box = QVBoxLayout()
            self.box.setContentsMargins(*margins)
            self.box.setSpacing(10)
            outer.addLayout(self.box)


def _green(words: str) -> QPushButton:
    button = QPushButton("+ " + tt(words))  # (the app's + Add pills)
    button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


# The window ----------------------------------------------------------------------------------------------------

class SproutsWindow(QDialog):
    """Tools → Sprouts."""

    def __init__(self, parent: QWidget | None = None, collection=None, open_store=None):
        from sprigcast.app import settings_window as sw
        from sprigcast.app.settings_parts import style as parts_style

        theme.ui_burst()
        super().__init__(parent)
        self.setWindowTitle(tt("Sprouts"))
        self.setObjectName("settingsWindow")  # Settings' one look
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self._short = self._size_to_screen(parent)
        self.setStyleSheet(sw.window_style() + parts_style() + (sw.SHORT_STYLE if self._short else "") + self._style())
        self.garden = Garden(collection if collection is not None else getattr(parent, "collection", None))
        self.open_store = open_store
        self.items = sprouts.all_sprouts()
        self.current: dict[str, Any] | None = None
        self._seen = -1
        self._compact: bool | None = None
        self._rows: list[StepRow] = []

        title = sw.heading(tt("Sprouts"), 24)
        mark = QLabel()
        mark.setPixmap(icons.tile_icon("sprig", "amber", size=26).pixmap(QSize(26, 26)))
        mark.setStyleSheet("background: transparent;")
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(mark)  # (0.8 flat, Petal pc-08) the window's tile, then its name, as every flat head
        top.addWidget(title)
        top.addStretch(1)

        # Left: Your Sprouts + New on a tinted bar, then Stream, Viewers, Waiting · N, Ready-Made as flat rows
        from sprigcast.app import card

        self.side = QFrame()
        self.side.setObjectName("settingsSide")
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        yours, _box = card.flat_section("Your Sprouts", 0, (0, 0, 0, 0))
        yours.bar.setStyleSheet(yours.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        self.yours = yours.bar
        self.new_button = _green("New")
        self.new_button.setStyleSheet(card.BAR_BUTTON + theme.SAVE_COLORS)
        self.new_button.setFixedHeight(28)
        self.new_button.setToolTip(tr("A new Sprout"))
        self.new_button.clicked.connect(lambda: self.make_new())
        self._yours_row = card.flat_bar_row(yours)
        self._yours_row.addStretch(1)
        self._yours_row.addWidget(self.new_button)
        self._yours_row.setContentsMargins(0, 0, 0, 0)  # (the words are the bar's own text: the button sits right)
        self._yours_words = yours.bar.text()
        side.addWidget(yours)
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.side_list = QVBoxLayout(holder)
        self.side_list.setContentsMargins(8, 4, 8, 8)
        self.side_list.setSpacing(2)
        self.side_scroll.setWidget(holder)
        side.addWidget(self.side_scroll, 1)
        self.picks = QButtonGroup(self)
        self.picks.setExclusive(True)

        # Right: the open Sprout
        self.right_scroll = QScrollArea()
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right = QWidget()
        self.right = QVBoxLayout(right)
        self.right.setContentsMargins(0, 0, 0, 0)
        self.right.setSpacing(0)
        self.right_scroll.setWidget(right)
        self._make_cards()

        self.foot = QHBoxLayout()
        self.foot.addStretch(1)
        self.done_button = QPushButton(tt("Done"))
        self.done_button.setStyleSheet(theme.REMOVE_PILL + theme.CANCEL_COLORS + sw.FOOT_STYLE)
        self.done_button.setMinimumWidth(104)
        self.done_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.done_button.setAutoDefault(False)
        self.done_button.clicked.connect(self.accept)
        self.foot.addWidget(self.done_button)

        # (0.8 flat, Petal set 7) the head, the list, the open Sprout and the foot are flat panes to the window's
        # edge, one hairline between them: the window's own fill is the line's colour and shows in the 1 px gaps
        edge, high = (18, 8) if self._short else (24, 12)
        head_bar, body, foot_bar = QWidget(), QWidget(), QWidget()
        for bar, name in ((head_bar, "settingsBar"), (body, "sproutPage"), (foot_bar, "settingsBar")):
            bar.setObjectName(name)
            bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        top.setContentsMargins(edge, high, edge, high)
        head_bar.setLayout(top)
        self.foot.setContentsMargins(edge, high, edge, high)
        foot_bar.setLayout(self.foot)
        inside = QVBoxLayout(body)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self.right_scroll)
        for scroll in (self.side_scroll, self.right_scroll):
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
            scroll.viewport().setStyleSheet("background: transparent;")
        right.setObjectName("sproutRight")
        right.setStyleSheet("#sproutRight { background: transparent; }")

        middle = QHBoxLayout()
        middle.setSpacing(1)
        middle.addWidget(self.side)
        middle.addWidget(body, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(1)
        root.addWidget(head_bar)
        root.addLayout(middle, 1)
        root.addWidget(foot_bar)

        self.watch = QTimer(self)
        self.watch.setInterval(WATCH_MS)
        self.watch.timeout.connect(self._look)
        self.fill_side()
        self.open_sprout(self.items[0]["id"] if self.items else "")
        self._set_compact(self.width() < COMPACT_BELOW)

    @staticmethod
    def _style() -> str:
        t = theme
        return (f"#settingsWindow QFrame#sproutCard {{ background: transparent; border: none; }}"
                f"#settingsWindow #sproutPage {{ background: {t.PANE_FILL}; border: none; }}"
                f"#settingsWindow QLabel#sproutHint {{ color: {t.MUTED}; font-size: 12px; font-weight: 600;"
                " background: transparent; border: none; padding: 0px; }"
                f"#settingsWindow QLabel#sideGroup {{ color: {t.LABEL}; font-size: 12px; font-weight: 900;"
                " letter-spacing: 1px; background: transparent; padding: 12px 8px 4px 8px; }"
                f"#settingsWindow QPushButton#sproutPick {{ text-align: left; color: {t.TEXT_BRIGHT};"
                " font-size: 14px; font-weight: 700; background: transparent; border: none; border-radius: 8px;"
                " padding: 7px 8px; }"
                f"#settingsWindow QPushButton#sproutPick:hover {{ background: {t.PANE_TITLE}; }}"
                f"#settingsWindow QPushButton#sproutPick:checked {{ background: {t.RAISED};"
                f" color: {t.TEXT_BRIGHT}; }}"
                f"#settingsWindow QPushButton#sproutPick[off=\"true\"] {{ color: {t.LABEL}; }}"
                f"#settingsWindow QFrame#waitRow {{ background: transparent; border: none; }}"
                f"#settingsWindow QFrame#sideRule {{ background: {t.PANE_LINE}; border: none; }}"
                f"#settingsWindow QPushButton#waitTile {{ background: {t.RAISED}; border: 1px solid {t.PANE_LINE};"
                f" border-radius: 8px; color: {t.TEXT_BRIGHT}; font-weight: 900; padding: 6px 8px; }}"
                f"#settingsWindow QPushButton#waitTile:hover {{ background: {t.RAISED_HOVER}; }}"
                f"#settingsWindow QFrame#waitRow QLabel {{ color: {t.TEXT}; font-weight: 600;"
                " background: transparent; }"
                f"#settingsWindow QLineEdit#sproutName {{ background: transparent; border: 1px solid transparent;"
                f" font-size: 20px; font-weight: 900; color: {t.TEXT_BRIGHT}; padding: 2px 6px; }}"
                f"#settingsWindow QLineEdit#sproutName:hover {{ border-color: {t.FIELD_EDGE}; }}"
                f"#settingsWindow QLineEdit#sproutName:focus {{ background: {t.FIELD}; border-color: {t.ACCENT}; }}"
                f"#settingsWindow QLabel#sproutNote {{ color: {t.WARN};"
                " font-weight: 700; background: transparent; }"
                # (0.8 flat) a When is a thin-edged chip on the pane, as every flat chip
                f"#settingsWindow QPushButton#whenChip {{ background: transparent; border: 1px solid {t.PANE_LINE};"
                f" border-radius: 10px; padding: 5px 12px 5px 6px; color: {t.TEXT_BRIGHT}; font-size: 13px;"
                " font-weight: 700; text-align: left; }"
                f"#settingsWindow QPushButton#whenChip:hover {{ background: {t.PANE_TITLE}; }}"
                f"#settingsWindow QPushButton#whenChip[missing=\"true\"] {{ color: {t.LABEL}; }}"
                f"#settingsWindow QLabel#emptyWords {{ color: {t.LABEL}; font-weight: 600; background: transparent; }}")

    def _size_to_screen(self, parent) -> bool:
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry() if screen is not None else None
        width, height = SIZE
        if room is not None:
            width, height = min(width, room.width() - 40), min(height, room.height() - 60)
        self.resize(max(width, 720), max(height, 480))
        return room is not None and room.height() < 900

    # The cards on the right --------------------------------------------------------------------------------------

    def _make_cards(self) -> None:
        # Header: icon, name, Try It, Stop (while it runs), on switch, ···
        self.head = Card()
        line = QHBoxLayout()
        line.setSpacing(10)
        self.icon_button = QPushButton()
        self.icon_button.setIconSize(QSize(32, 32))
        self.icon_button.setFixedSize(40, 40)
        self.icon_button.setToolTip(tr("Pick its icon"))
        self.icon_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.icon_button.setStyleSheet("QPushButton { background: transparent; border: none; }")
        self.icon_button.clicked.connect(self._pick_icon)
        self.name_box = QLineEdit()
        self.name_box.setObjectName("sproutName")
        self.name_box.setMaxLength(60)
        self.name_box.setAccessibleName(tr("Sprout name"))
        self.name_box.editingFinished.connect(self._renamed)
        self.try_button = QPushButton(tt("Try It"))
        from sprigcast.app import card

        self.try_button.setStyleSheet(card.BAR_BUTTON + theme.APPLY_COLORS)  # (Petal 12-23) sky blue
        self.try_button.setToolTip(tr("Runs the steps as they are now, for a made-up viewer. Nothing goes to chat, "
                                      "and going live, recording, chat modes, clips, shoutouts and punishments "
                                      "are left out."))
        self.try_button.clicked.connect(self._try)
        self.stop_button = QPushButton(tt("Stop"))
        self.stop_button.setStyleSheet(theme.REMOVE_PILL + card.BAR_BUTTON)
        self.stop_button.setToolTip(tr("Stop it now: what it changed goes back at once"))
        self.stop_button.clicked.connect(self._stop)
        self.on_switch = Switch()
        self.on_switch.setToolTip(tr("On: it listens for its Whens"))
        self.on_switch.toggled.connect(self._switched)
        self.head_more = QPushButton()
        self.head_more.setIcon(icons.icon("menu", theme.TEXT, 18))
        self.head_more.setFixedSize(34, 34)
        self.head_more.setToolTip(tr("More"))
        self.head_more.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 17px; }}"
                                     f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}")
        self.head_more.clicked.connect(self._head_menu)
        for button in (self.try_button, self.stop_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(30)
        line.addWidget(self.icon_button)
        line.addWidget(self.name_box, 1)
        line.addWidget(self.try_button)
        line.addWidget(self.stop_button)
        line.addWidget(self.on_switch)
        line.addWidget(self.head_more)
        self.head.box.addLayout(line)
        self.note = QLabel()
        self.note.setObjectName("sproutNote")
        self.note.setWordWrap(True)
        self.head.box.addWidget(self.note)
        self.right.addWidget(self.head)

        self.add_when = _green("Add")
        self.add_when.setToolTip(tr("Add a When"))
        self.add_when.clicked.connect(self._pick_when)
        self.when_card = Card("When", self.add_when, "Any of These Starts It")
        self.chips_holder = QWidget()
        self.chips = _FlowBox(self.chips_holder)
        self.when_card.box.addWidget(self.chips_holder)
        self.right.addWidget(self.when_card)

        self.add_step = _green("Add Step")
        self.add_step.clicked.connect(self._pick_step)
        self.do_card = Card("Do", self.add_step, "Top to Bottom", margins=(0, 0, 0, 12))
        self.do_card.box.setSpacing(0)
        self.steps_box = QVBoxLayout()
        self.steps_box.setSpacing(0)  # (0.8 flat) rows edge to edge, a hairline under each
        self.do_card.box.addLayout(self.steps_box)
        self.no_steps = QLabel(tr("No steps yet. Add Step picks what happens, in order."))
        self.no_steps.setObjectName("emptyWords")
        self.no_steps.setContentsMargins(20, 12, 20, 0)
        self.do_card.box.addWidget(self.no_steps)
        self.pace = QWidget()
        pace = QHBoxLayout(self.pace)
        pace.setContentsMargins(20, 12, 20, 0)
        pace.setSpacing(10)
        self.wait_box = QSpinBox()
        self.wait_box.setRange(0, 86_400)
        self.wait_box.setGroupSeparatorShown(False)
        self.wait_box.setSpecialValueText(tr("No Wait"))
        self.wait_box.setFixedWidth(96)  # (Petal 422) the number alone in the box, "sec" outside it
        self.wait_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wait_box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.wait_unit = QLabel(tr("sec"))
        self.wait_unit.setObjectName("setRowName")
        self.wait_box.valueChanged.connect(lambda v: self.wait_unit.setVisible(v > 0))
        self.wait_box.setToolTip(tr("How long one viewer waits before they can set it off again"))
        self.wait_box.editingFinished.connect(self._pace_changed)
        self.one_switch = Switch()
        self.one_switch.setToolTip(tr("On: when several viewers set it off, they take turns in the line"))
        self.one_switch.toggled.connect(lambda _on: self._pace_changed())
        waits, one = QLabel(tt("Each Viewer Waits")), QLabel(tt("One At a Time"))
        for label in (waits, one):
            label.setObjectName("setRowName")
        pace.addWidget(waits)
        pace.addWidget(self.wait_box)
        pace.addWidget(self.wait_unit)
        pace.addSpacing(18)
        pace.addWidget(one)
        pace.addWidget(self.one_switch)
        pace.addStretch(1)
        self.do_card.box.addWidget(self.pace)
        self.right.addWidget(self.do_card)  # (Petal 12-23) cards hug their rows: the column ends higher instead

        self.empty = Card()
        from sprigcast.app.empty import EmptyState

        nap = EmptyState("Press + New, or start from a Ready-Made one on the left.",
                         "+ New Sprout", lambda: self.make_new(), green=True, title="No Sprouts Yet")
        self.empty_words = nap.label
        self.empty.box.addStretch(1)
        self.empty.box.addWidget(nap)
        self.empty.box.addStretch(1)
        self.right.addWidget(self.empty, 100)  # (shown alone: it takes the room)
        self.right.addStretch(1)

    # The left column ---------------------------------------------------------------------------------------------

    def _clear_side(self) -> None:
        while self.side_list.count():
            item = self.side_list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                if isinstance(widget, QPushButton):
                    self.picks.removeButton(widget)
                widget.hide()
                widget.deleteLater()

    def _group(self, words: str) -> None:
        label = QLabel(words.upper())
        label.setObjectName("sideGroup")
        self.side_list.addWidget(label)
        self._group_labels.append(label)
        self.side_list.addWidget(self._rule())

    def _rule(self) -> QFrame:
        """(Petal 12-23) folded to tiles: a thin line between groups, where their names were."""
        rule = QFrame()
        rule.setObjectName("sideRule")
        rule.setFixedHeight(1)
        rule.setVisible(bool(self._compact))
        self._rules.append(rule)
        return rule

    def fill_side(self) -> None:
        self._clear_side()
        self._group_labels: list[QLabel] = []
        self._rules: list[QFrame] = []
        self.pick_buttons: dict[str, QPushButton] = {}
        stream_ones = [s for s in self.items if s["when"] and all(w["kind"] in sprouts.STREAM for w in s["when"])]
        viewer_ones = [s for s in self.items if s not in stream_ones]
        grouped = bool(stream_ones) and bool(viewer_ones)  # (sproutlive) Stream and Viewers once both are there
        for words, group in ((tr("Stream"), stream_ones), (tr("Viewers"), viewer_ones)) if grouped else \
                (("", self.items),):
            if words:
                self._group(words)
            for sprout in group:
                button = QPushButton(sprout["name"])
                button.setObjectName("sproutPick")
                button.setCheckable(True)
                button.setIcon(self._sprout_icon(sprout))
                button.setIconSize(QSize(26, 26))
                button.setProperty("off", "false" if sprout["on"] else "true")
                button.setToolTip("" if sprout["on"] else tr("Off"))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _c=False, i=sprout["id"]: self.open_sprout(i))
                self.picks.addButton(button)
                self.side_list.addWidget(button)
                self.pick_buttons[sprout["id"]] = button
        self.waiting_at = self.side_list.count()
        self._fill_waiting(sprouts.state().get("waiting", []))
        self._group(tr("Ready-Made"))
        for name, icon, whens, steps in READY:
            button = QPushButton(tr(name))
            button.setObjectName("sproutPick")
            button.setIcon(_tile(icon, "slate", 26))
            button.setIconSize(QSize(26, 26))
            button.setToolTip(tr("Start a new Sprout from this one"))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _c=False, r=(name, icon, whens, steps): self.make_new(r))
            self.side_list.addWidget(button)
        self.side_list.addStretch(1)
        if self.current is not None and self.current["id"] in self.pick_buttons:
            self.pick_buttons[self.current["id"]].setChecked(True)
        self._compact = None
        self._set_compact(self.width() < COMPACT_BELOW)

    def _fill_waiting(self, waiting: list[dict]) -> None:
        self.wait_rows: list[QWidget] = []  # shown with words
        self.wait_tile: QPushButton | None = None  # folded: a tile with the count that opens the line
        if not waiting:
            return
        label = QLabel(tr("Waiting · {n}", n=len(waiting)).upper())
        label.setObjectName("sideGroup")
        self.side_list.insertWidget(self.waiting_at, label)
        self.wait_rows.append(label)
        tile = self.wait_tile = QPushButton(str(len(waiting)))
        tile.setObjectName("waitTile")
        tile.setIcon(_tile("hourglass", "amber", 22))
        tile.setIconSize(QSize(22, 22))
        tile.setToolTip(tr("Waiting · {n}", n=len(waiting)))
        tile.setCursor(Qt.CursorShape.PointingHandCursor)
        tile.clicked.connect(lambda: self._waiting_menu(waiting))
        for n, row in enumerate(waiting):
            frame = QFrame()
            frame.setObjectName("waitRow")
            line = QHBoxLayout(frame)
            line.setContentsMargins(8, 4, 4, 4)
            line.setSpacing(8)
            logo = QLabel()
            logo.setPixmap(platform_logos.tile(row.get("platform") or "twitch", 22))
            words = QLabel(f"{row['user']} · {row['name']}")
            words.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            words.setToolTip(words.text())
            out = QPushButton()
            theme.make_cross(out, 22)  # (Petal set 7) a plain x skips: the red x only closes windows
            out.setToolTip(tr("Take them out of the line: their points go back"))
            out.clicked.connect(lambda _c=False, i=row["id"]: (sprouts.drop(i), self._look(force=True)))
            line.addWidget(logo)
            line.addWidget(words, 1)
            line.addWidget(out)
            self.side_list.insertWidget(self.waiting_at + 1 + n, frame)
            self.wait_rows.append(frame)
        self.side_list.insertWidget(self.waiting_at + 1 + len(waiting), tile)  # name, rows, then the folded tile

    def _waiting_menu(self, waiting: list[dict]) -> None:
        menu = QMenu(self)
        for row in waiting:
            action = menu.addAction(QIcon(platform_logos.tile(row.get("platform") or "twitch", 18)),
                                    f"{row['user']} · {row['name']}")
            action.setToolTip(tr("Take them out of the line: their points go back"))
            action.triggered.connect(lambda _c=False, i=row["id"]: (sprouts.drop(i), self._look(force=True)))
        if self.wait_tile is not None:
            menu.exec(self.wait_tile.mapToGlobal(QPoint(self.wait_tile.width(), 0)))

    def _sprout_icon(self, sprout: dict) -> QIcon:
        name = sprout.get("icon") or ""
        if name not in SPROUT_ICONS:
            first = sprout["do"][0]["kind"] if sprout["do"] else ""
            return _tile(*STEP_ICONS.get(first, ("sprig", "green")), 26)
        return _tile(name, icons_colour(name), 26)

    # Opening, making and saving a Sprout -------------------------------------------------------------------------

    def open_sprout(self, sprout_id: str) -> None:
        self.current = next((copy.deepcopy(s) for s in self.items if s["id"] == sprout_id), None)
        shown = self.current is not None
        for card in (self.head, self.when_card, self.do_card):
            card.setVisible(shown)
        self.empty.setVisible(not shown)
        if not shown:
            return
        button = self.pick_buttons.get(sprout_id)
        if button is not None:
            button.setChecked(True)
        self.fill_sprout()

    def make_new(self, ready: tuple | None = None) -> None:
        if ready is None:
            raw = {"name": tr("New Sprout"), "when": [], "do": []}
        else:
            name, icon, whens, steps = ready
            steps = copy.deepcopy(steps)
            for step in steps:
                if step["kind"] == "mute" and self.garden.mics:
                    step["sound"] = self.garden.mics[0]
                elif step["kind"] in ("brightness", "flip") and self.garden.screens:  # the game or screen
                    step["on_kind"], step["on"] = "source", self.garden.screens[0]
            raw = {"name": tr(name), "icon": icon, "when": copy.deepcopy(whens), "do": steps}
        try:
            saved = sprouts.save(sprouts.clean(raw))
        except ValueError as error:
            self.note.setText(tr(str(error)))
            return
        self.items = sprouts.all_sprouts()
        self.fill_side()
        self.open_sprout(saved["id"])
        if ready is None:
            self.name_box.setFocus()
            self.name_box.selectAll()

    def fill_sprout(self) -> None:
        sprout = self.current
        if sprout is None:
            return
        self.icon_button.setIcon(self._sprout_icon(sprout))
        self.name_box.setText(sprout["name"])
        self.on_switch.blockSignals(True)
        self.on_switch.setChecked(sprout["on"])
        self.on_switch.blockSignals(False)
        self._fill_whens()
        self._fill_steps()
        self.wait_box.blockSignals(True)
        self.wait_box.setValue(int(sprout["viewer_wait_s"]))
        self.wait_box.blockSignals(False)
        self.wait_unit.setVisible(self.wait_box.value() > 0)
        self.one_switch.blockSignals(True)
        self.one_switch.setChecked(sprout["one_at_a_time"])
        self.one_switch.blockSignals(False)
        # (Fir) one at a time and each viewer's wait mean nothing for Stream Whens
        stream_only = bool(sprout["when"]) and all(w["kind"] in sprouts.STREAM for w in sprout["when"])
        self.pace.setVisible(not stream_only)
        self._show_note()
        self._look(force=True)

    def _show_note(self, problem: str = "") -> None:
        sprout = self.current
        if problem:
            words = problem
        elif sprout is not None and not sprout["when"]:
            words = tr("Add a When, so something can set it off.")
        elif sprout is not None and not sprout["do"]:
            words = tr("Add a step, so it does something.")
        elif sprout is not None and any(summary(s, self.garden)[1] for s in sprout["do"]):
            words = tr("A step still needs something picked.")
        else:
            needs = [n for n in (sprouts.when_needs(w) for w in (sprout or {}).get("when", [])) if n]
            words = tr("{what} for one of its Whens.", what=tr(needs[0])) if needs else ""
        self.note.setText(words)
        self.note.setVisible(bool(words))

    def commit(self) -> bool:
        """Save the open Sprout now, unless something's wrong with it (said in its header)."""
        sprout = self.current
        if sprout is None:
            return False
        problem = sprouts.why_not(sprout)
        if problem:
            # Everything else is still kept: a rename or a step isn't lost to a command word. An unfinished When
            # starts nothing; one with a word that's taken is saved only if it was already (the Chat Bot's came later)
            before = (sprouts.get(sprout["id"]) or {}).get("when", [])
            whens = [w for w in sprout["when"] if w in before or not sprouts.taken(sprout, w)]
            sprouts.save({**sprout, "when": whens})
            self.items = sprouts.all_sprouts()
            self._show_note(tr(problem))
            return False
        saved = sprouts.save(sprout)
        self.current = copy.deepcopy(saved)
        self.items = sprouts.all_sprouts()
        self._show_note()
        return True

    def _renamed(self) -> None:
        if self.current is None:
            return
        name = " ".join(self.name_box.text().split()) or tr("New Sprout")
        if name == self.current["name"]:
            return
        self.current["name"] = name
        self.commit()
        button = self.pick_buttons.get(self.current["id"])
        if button is not None:
            button.setText("" if self._compact else name)
            button.setToolTip(name if self._compact else "")

    def _switched(self, on: bool) -> None:
        if self.current is None:
            return
        self.current["on"] = on
        self.commit()
        button = self.pick_buttons.get(self.current["id"])
        if button is not None:
            button.setProperty("off", "false" if on else "true")
            button.style().unpolish(button)
            button.style().polish(button)

    def _pace_changed(self) -> None:
        if self.current is None:
            return
        self.current["viewer_wait_s"] = self.wait_box.value()
        self.current["one_at_a_time"] = self.one_switch.isChecked()
        self.commit()

    def _pick_icon(self) -> None:
        menu = QMenu(self)
        for name in SPROUT_ICONS:
            action = menu.addAction(_tile(name, icons_colour(name), 22), "")
            action.setToolTip(name)
            action.triggered.connect(lambda _c=False, n=name: self._set_icon(n))
        menu.exec(self.icon_button.mapToGlobal(QPoint(0, self.icon_button.height())))

    def _set_icon(self, name: str) -> None:
        if self.current is None:
            return
        self.current["icon"] = name
        self.commit()
        self.icon_button.setIcon(self._sprout_icon(self.current))
        button = self.pick_buttons.get(self.current["id"])
        if button is not None:
            button.setIcon(self._sprout_icon(self.current))

    def _head_menu(self) -> None:
        if self.current is None:
            return
        menu = QMenu(self)
        copy_it = menu.addAction(icons.icon("copy", theme.TEXT, 18), tt("Make a Copy"))
        copy_it.triggered.connect(self._copy)
        menu.addSeparator()
        remove = menu.addAction(icons.icon("trash", theme.TEXT, 18), tt("Remove Sprout"))
        remove.triggered.connect(self._remove)
        menu.exec(self.head_more.mapToGlobal(QPoint(0, self.head_more.height())))

    def _copy(self) -> None:
        if self.current is None:
            return
        raw = copy.deepcopy(self.current)
        raw.pop("id", None)
        raw["name"] = tr("{name} Copy", name=raw["name"])[:60]
        for when in raw["when"]:
            if when["kind"] == "command":
                when["word"] = ""  # two Sprouts can't share a word
        try:
            saved = sprouts.save(sprouts.clean(raw))
        except ValueError as error:
            self._show_note(tr(str(error)))
            return
        self.items = sprouts.all_sprouts()
        self.fill_side()
        self.open_sprout(saved["id"])

    def _remove(self) -> None:
        from sprigcast.app import message as msgbox

        if self.current is None:
            return
        words = tr("Remove “{name}”? Anyone waiting for it gets their points back.", name=self.current["name"])
        if not msgbox.confirm(self, "Remove Sprout", words, tt("Remove"), tt("Keep It")):
            return
        sprouts.delete(self.current["id"])
        self.items = sprouts.all_sprouts()
        self.current = None
        self.fill_side()
        self.open_sprout(self.items[0]["id"] if self.items else "")

    # When --------------------------------------------------------------------------------------------------------

    def _fill_whens(self) -> None:
        self.chips.clear()
        for n, when in enumerate(self.current["when"]):
            shown = when
            if when["kind"] == "command" and self.width() < SHORT_CHIPS_BELOW:  # (Petal set 7) points drop first
                shown = {**when, "cost": 0}
            said, missing = summary(shown, self.garden, step=False)
            label = tr(sprouts.WHENS[when["kind"]][0])
            chip = QPushButton(f"{label} · {said}" if said else label)
            chip.setObjectName("whenChip")
            chip.setProperty("missing", "true" if missing else "false")
            places = when.get("places") or []
            platform = when.get("platform") or (places[0] if len(places) == 1 else "")
            if when["kind"] == "gift":
                platform = "tiktok"
            if platform:
                chip.setIcon(QIcon(platform_logos.tile(platform, 22)))
            else:
                chip.setIcon(_tile(*WHEN_ICONS.get(when["kind"], ("sprig", "green")), 22))
            chip.setIconSize(QSize(22, 22))
            needs = sprouts.when_needs(when)
            chip.setToolTip(tr(needs) if needs else tr("Change it"))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, i=n: self._edit_when(i))
            self.chips.add(chip)
        if not self.current["when"]:
            words = QLabel(tr("Nothing sets it off yet."))
            words.setObjectName("emptyWords")
            self.chips.add(words)

    def _pick_when(self) -> None:
        picker = Picker("Add a When", {k: v for k, v in sprouts.WHENS.items() if k not in sprouts.WHENS_NOT_IN_WINDOW}, WHEN_ICONS, parent=self)
        picker.picked.connect(self._new_when)
        picker.show_under(self.add_when)

    def _new_when(self, kind: str) -> None:
        when = sprouts.clean_when({"kind": kind})
        if when is None or self.current is None:
            return
        if kind == "command" and sprouts.is_big(self.current["do"]):
            when["who"] = "moderators"  # it switches blooms or goes live: Mods, until you pick others
        if len(self.current["when"]) >= sprouts.MOST_WHENS:
            self._show_note(tr("That's {n} Whens, the most one Sprout can have.", n=sprouts.MOST_WHENS))
            return
        if kind in ("live", "offline", "bloom", "record", "ad", "every", "hype", "clip"):  # nothing to fill in first
            answer = when
        else:
            answer = self._edit(when, step=False, new=True)
        if answer is None:
            return
        self.current["when"].append(answer)
        self.commit()
        self.fill_side_keep()
        self.fill_sprout()

    def _edit_when(self, at: int) -> None:
        answer = self._edit(self.current["when"][at], step=False)
        if answer is False:
            return
        if answer is None:
            del self.current["when"][at]
        else:
            self.current["when"][at] = answer
        self.commit()
        self.fill_side_keep()
        self.fill_sprout()

    def fill_side_keep(self) -> None:
        """The left column again (a When can move a Sprout between Stream and Viewers)."""
        self.fill_side()

    # Do ----------------------------------------------------------------------------------------------------------

    def _fill_steps(self) -> None:
        for row in self._rows:
            row.hide()
            row.deleteLater()
        self._rows = []
        for step in self.current["do"]:
            row = StepRow(step, self.garden, sprouts.needs(step))
            row.edit.connect(self._edit_step)
            row.menu.connect(self._step_menu)
            row.add_plugin.connect(self._add_plugin)
            row.dragged.connect(self._drag_to)
            row.dropped.connect(lambda _r: self._dropped())
            self.steps_box.addWidget(row)
            self._rows.append(row)
        self.no_steps.setVisible(not self._rows)

    def _pick_step(self) -> None:
        from sprigcast import light_steps

        hide = () if light_steps.available() else ("lights",)  # (Lights office) only once a light is added
        table = {k: row for k, row in sprouts.STEPS.items() if k not in sprouts.NOT_IN_WINDOW}  # the new page shows those
        picker = Picker("Add Step", table, STEP_ICONS, hide=hide, parent=self)
        picker.picked.connect(self._new_step)
        picker.show_under(self.add_step)

    def _new_step(self, kind: str) -> None:
        step = sprouts.clean_step({"kind": kind})
        if step is None or self.current is None:
            return
        if len(self.current["do"]) >= sprouts.MOST_STEPS:
            self._show_note(tr("That's {n} steps, the most one Sprout can have.", n=sprouts.MOST_STEPS))
            return
        answer = step if kind == "clip" else self._edit(step, step=True, new=True)
        if answer is None or answer is False:
            return
        self.current["do"].append(answer)
        self.commit()
        self.fill_sprout()

    def _edit_step(self, row: StepRow) -> None:
        at = self._rows.index(row)
        if self.current["do"][at]["kind"] == "clip":
            return  # nothing to set
        answer = self._edit(self.current["do"][at], step=True)
        if answer is False:
            return
        if answer is None:
            del self.current["do"][at]
        else:
            self.current["do"][at] = answer
        self.commit()
        self.fill_sprout()

    def _step_menu(self, row: StepRow, at_point: QPoint) -> None:
        at = self._rows.index(row)
        menu = QMenu(self)
        if self.current["do"][at]["kind"] != "clip":
            menu.addAction(icons.icon("edit", theme.TEXT, 18), tt("Change…")).triggered.connect(
                lambda: self._edit_step(row))
        up = menu.addAction(tt("Move Up"))
        up.setEnabled(at > 0)
        up.triggered.connect(lambda: self._move(at, at - 1))
        down = menu.addAction(tt("Move Down"))
        down.setEnabled(at < len(self._rows) - 1)
        down.triggered.connect(lambda: self._move(at, at + 1))
        menu.addAction(icons.icon("copy", theme.TEXT, 18), tt("Make a Copy")).triggered.connect(
            lambda: self._copy_step(at))
        menu.addSeparator()
        menu.addAction(icons.icon("trash", theme.TEXT, 18), tt("Remove")).triggered.connect(
            lambda: self._remove_step(at))
        menu.exec(at_point)

    def _move(self, at: int, to: int) -> None:
        steps = self.current["do"]
        steps.insert(to, steps.pop(at))
        self.commit()
        self.fill_sprout()

    def _copy_step(self, at: int) -> None:
        if len(self.current["do"]) >= sprouts.MOST_STEPS:
            return
        self.current["do"].insert(at + 1, copy.deepcopy(self.current["do"][at]))
        self.commit()
        self.fill_sprout()

    def _remove_step(self, at: int) -> None:
        del self.current["do"][at]
        self.commit()
        self.fill_sprout()

    def _drag_to(self, row: StepRow, y: int) -> None:
        """A step dragged by its grip: it takes the place of the row under the pointer, as it moves."""
        at = self._rows.index(row)
        to = at
        for n, other in enumerate(self._rows):
            if other is not row and other.geometry().top() <= y <= other.geometry().bottom():
                to = n
        if to != at:
            self._rows.insert(to, self._rows.pop(at))
            self.current["do"].insert(to, self.current["do"].pop(at))
            self.steps_box.removeWidget(row)
            self.steps_box.insertWidget(to, row)

    def _dropped(self) -> None:
        self.commit()

    def _add_plugin(self, plugin: str) -> None:
        if self.open_store is not None:
            self.open_store(plugin)
            self.fill_sprout()  # Needs <plugin> goes once it's added

    # Pop-ups -----------------------------------------------------------------------------------------------------

    def _edit(self, row: dict, step: bool, new: bool = False):
        """The When or step after its pop-up: a dict, None (Remove), or False (Cancel)."""
        from sprigcast.app.modal import modal

        card = EditCard(row, self.garden, step, new=new, parent=self)
        if not step:
            card.check = lambda when: tr(sprouts.why_not({**self.current, "when": [when]}))
        if not modal(card):
            return None if new else False
        return card.values()

    # Try It, Stop and the waiting line ---------------------------------------------------------------------------

    def _try(self) -> None:
        if self.current is not None:
            sprouts.RESULTS.pop(self.current["id"], None)
            self._tried = self.current["id"]
            sprouts.try_it(self.current)
            self._look(force=True)

    def _stop(self) -> None:
        if self.current is not None:
            sprouts.stop(self.current["id"])
            self._look(force=True)

    def _look(self, force: bool = False) -> None:
        if not force and sprouts.version == self._seen:
            return
        self._seen = sprouts.version
        state = sprouts.state()
        running = {r["sprout"] for r in state.get("running", [])}
        self.stop_button.setVisible(self.current is not None and self.current["id"] in running)
        self._show_result(running)
        for widget in getattr(self, "wait_rows", []):
            self.side_list.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        if getattr(self, "wait_tile", None) is not None:
            self.side_list.removeWidget(self.wait_tile)
            self.wait_tile.hide()
            self.wait_tile.deleteLater()
        self._fill_waiting(state.get("waiting", []))
        self._show_waiting()

    def _show_result(self, running: set) -> None:
        """How Try It went, in the header, until the Sprout is changed or another is opened."""
        sid = self.current["id"] if self.current is not None else ""
        if not sid or getattr(self, "_tried", "") != sid or sid in running or sid not in sprouts.RESULTS:
            return
        self._tried = ""
        words = result_words(self.current, sprouts.RESULTS[sid])
        if words:
            self._show_note(words)

    def _show_waiting(self) -> None:
        for widget in self.wait_rows:
            widget.setVisible(not self._compact)
        if self.wait_tile is not None:
            self.wait_tile.setVisible(bool(self._compact))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.watch.start()
        from sprigcast.app import size_limits
        from sprigcast.app.card import fit_window

        fit_window(self)
        size_limits.on_show(self)  # (user 12-27) a smallest and largest size to drag it to

    def hideEvent(self, event) -> None:  # noqa: N802
        self.watch.stop()
        super().hideEvent(event)

    def done(self, result: int) -> None:  # noqa: D401
        self.name_box.blockSignals(True)
        if self.current is not None and self.name_box.text().strip() != self.current["name"]:
            self.name_box.blockSignals(False)
            self._renamed()
        super().done(result)

    # A narrow window folds the left column to its icon tiles ----------------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._set_compact(event.size().width() < COMPACT_BELOW)
        narrow = event.size().width() < SHORT_CHIPS_BELOW
        if narrow != getattr(self, "_short_chips", None):
            self._short_chips = narrow
            if self.current is not None:
                self._fill_whens()

    def _set_compact(self, compact: bool) -> None:
        from sprigcast.app import settings_window as sw

        if compact == self._compact:
            return
        self._compact = compact
        self.side.setFixedWidth(sw.SIDE_COMPACT if compact else 260)
        self.yours.setText("" if compact else self._yours_words)  # (its New button stays in the bar)
        self.new_button.setText("+" if compact else "+ " + tt("New"))
        names = {s["id"]: s["name"] for s in self.items}
        for sprout_id, button in self.pick_buttons.items():
            name = names.get(sprout_id, "")
            button.setText("" if compact else name)
            button.setToolTip(name if compact else "")
        for i in range(self.side_list.count()):
            widget = self.side_list.itemAt(i).widget()
            if widget is None or widget in self.pick_buttons.values():
                continue
            if widget.objectName() == "waitTile":
                continue
            if isinstance(widget, QPushButton):  # a Ready-Made one
                name = widget.accessibleName() or widget.text()
                widget.setAccessibleName(name)
                widget.setText("" if compact else name)
                widget.setToolTip(name if compact else tr("Start a new Sprout from this one"))
            elif widget.objectName() == "sideRule":
                widget.setVisible(compact)
            elif widget.objectName() != "waitTile":
                widget.setVisible(not compact)  # group names and the waiting line need words
        self._show_waiting()


def icons_colour(name: str) -> str:
    return {"sprig": "green", "star": "yellow", "bulb": "amber", "sound": "orange", "chat": "lime", "live": "rose",
            "bloom": "green", "palette": "rose", "people": "violet", "clock": "amber", "target": "rose",
            "film": "orange", "picture": "blue", "mute": "slate", "skull": "orange", "gamepad": "teal",
            "undo": "violet"}.get(name, "green")


class _FlowBox:
    """The When chips: a row that wraps to the next line when the card is narrow."""

    def __init__(self, holder: QWidget):
        from sprigcast.app.live_panel import FlowLayout

        self.layout = FlowLayout(holder, spacing=10)

    def add(self, widget: QWidget) -> None:
        self.layout.addWidget(widget)

    def clear(self) -> None:
        while self.layout.count():
            item = self.layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()


def open_sprouts(window) -> SproutsWindow:
    """From the main window: Tools › Sprouts."""
    from sprigcast.app.modal import modal

    def store(plugin: str) -> None:
        window.open_plugin_store(find=plugin)

    dialog = SproutsWindow(window, getattr(window, "collection", None),
                           store if hasattr(window, "open_plugin_store") else None)
    modal(dialog)
    return dialog
