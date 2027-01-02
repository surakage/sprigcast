"""Alerts' settings (user 2026-12-29 "The alert page needs a makeover ... still feel clunky", "no option to create custom
and different variations of an alert"; Petal pc-08 ALERTS-SPEC, user "Looks good"). Two levels, nothing deeper:

    a step       Twitch, YouTube, Kick, TikTok, My Alerts: its alerts as cards (play, switch, name, "3 versions")
    an alert     its versions as tiles, then one panel with four tabs: Alert | Picture | Text | Motion
                 (one of My Alerts has How It Plays first, and no versions)

The source class asks for it with `alerts_page = True`, and names the steps drawn here in `own_pages`.

Nothing here is a field of the pop-up. The settings of every alert wait in the pop-up's `_lazy_values` (a dict the
pop-up saves from), and each step has one set of boxes, filled in for the version that's open: 1,400 boxes are never
made. A box writes its part straight back: the everyday alert's into its own setting (cheer_text), a version's or an
own alert's into its row's "set". Rows are replaced, never changed in place, so Save can tell what changed.
"""

from __future__ import annotations

import logging
import math
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QLocale, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, settings_parts, theme
from sprigcast.app.card import FIELD_STYLE, combo
from sprigcast.core import alert_versions as av
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

ACROSS = 3
CARD_H, MINE_H, TILE_H = 96, 108, 40
WORDS_W = 280  # Message, Small Message
COLOR_W = 130
WIDE = 1040  # the pop-up (Petal), where the screen has it
SIDE_W = 256  # its Preview column
MINE = "mine"
MINE_STEP = "My Alerts"
PLAY_INK = "#081a33"
ICONS = {"follow": "heart", "sub": "pack:star", "resub": "pack:refresh", "gift": "pack:gift", "cheer": "pack:gem",
         "raid": "pack:people", "redeem": "pack:target", "share": "pack:share", "likes": "heart",
         "hello": "pack:smile", "hype": "pack:train", MINE: "pack:star"}
TABS = (("alert", "Alert"), ("picture", "Picture"), ("text", "Text"), ("motion", "Motion"))
HOW = ("how", "How It Plays")
UNITS = {"cheer": "Bits", "raid": "raiders", "gift": "subs", "resub": "months", "likes": "likes"}
CHEER_UNITS = {"kick": "Kicks", "tiktok": "coins", "youtube": "$"}
WHO_NAMES = {"everyone": "Everyone", "subscribers": "Subscribers", "vips": "VIPs", "moderators": "Mods"}
# what Use on All Alerts copies: the words' look, not where they sit or how they move
LOOK_PARTS = ("text_style", "text_font", "text_fill_color", "text_edge_color", "text_edge_size", "text_shadow_color",
              "text_shadow_size", "text_shadow_soft", "text_size", "sub_font", "sub_fill_color", "sub_edge_color",
              "sub_size", "sub_match", "sub_edge_size", "sub_shadow_color", "sub_shadow_size", "sub_shadow_soft",
              "own_look", "text_color", "card_color", "accent_color")
SMALL = ("sub_font", "sub_fill_color", "sub_edge_color", "sub_size", "sub_match", "sub_edge_size", "sub_shadow_color",
         "sub_shadow_size", "sub_shadow_soft")
OWN_COLORS = ("card_color", "accent_color")  # the card's, where an alert has its own
SMALL_FROM = {"sub_edge_size": "text_edge_size", "sub_shadow_color": "text_shadow_color",
              "sub_shadow_size": "text_shadow_size", "sub_shadow_soft": "text_shadow_soft"}


def wanted(cls) -> bool:
    return bool(getattr(cls, "alerts_page", False))


def _module(cls):
    """The plugin's own module, as it's installed: its places, alerts and parts."""
    return sys.modules[cls.__module__]


def lazy_keys(cls) -> set[str]:
    """Every setting that belongs to one alert: kept as a value, never a box of the pop-up's."""
    if not wanted(cls):
        return set()
    from sprigcast.app import plugin_steps

    placed = {k for _title, keys in plugin_steps.own_steps(cls) for k in keys or ()}
    al = _module(cls)
    mine = tuple(al.place_key(p, k, "") for p, k in al._ALL)
    return {k for k in cls.defaults if k not in placed
            and (k.startswith(mine) or k in ("min_bits", "min_raid") or k[:4] == "bits" and k[4:5].isdigit())}


def _n(value: int) -> str:
    """"1,000" as your language writes it."""
    here = QLocale()
    here.setNumberOptions(here.numberOptions() & ~QLocale.NumberOption.OmitGroupSeparator)
    return here.toString(int(value))


def _whole(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def rule_words(row: dict[str, Any], rewards: dict[str, str]) -> str:
    """A version's name from its rule, in your language ("1,000 or More", "Exactly 69", "Tier 3")."""
    rule, value = row.get("rule"), row.get("value")
    if rule in av.AMOUNTS:
        n = _whole(value)
        if str(row.get("for", "")).endswith(":resub"):
            words = ("Exactly 1 Month" if n == 1 else "Exactly {n} Months") if rule == "exactly" else (
                "1 Month or More" if n == 1 else "{n} Months or More")
        else:
            words = "Exactly {n}" if rule == "exactly" else "{n} or More"
        return tt(words, n=_n(n)) if "{n}" in words else tt(words)
    if rule == "tier":
        return tt(dict(av.TIERS).get(str(value or "1"), "Tier 1"))
    if rule == "reward":
        value = str(value or "").strip()
        return rewards.get(value, value) or tt("Pick a Reward")
    return tt("Random")


def names(rows: list[dict[str, Any]], rewards: dict[str, str]) -> list[str]:
    """Every tile's name; a second one that would read the same gets a 2."""
    seen: dict[str, int] = {}
    out = []
    for row in rows:
        name = rule_words(row, rewards)
        seen[name] = seen.get(name, 0) + 1
        out.append(f"{name} {seen[name]}" if seen[name] > 1 else name)
    return out


# Small parts ---------------------------------------------------------------------------------------------------

def _line(*parts: QWidget, gap: int = 10) -> QWidget:
    holder = QWidget()
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(gap)
    for part in parts:
        lay.addWidget(part)
    return holder


def _unit(text: str) -> QLabel:
    label = QLabel(tr(text) if text else "")
    label.setObjectName("typedUnit")
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 700; background: transparent;")
    return label


def _axis(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent;")
    return label


def _spin(least: int, most: int, wide: int = 62) -> QSpinBox:
    from sprigcast.app.settings_dialog import _snug_number

    box = QSpinBox()
    box.setRange(least, most)
    box.setGroupSeparatorShown(most >= 10_000)
    box.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
    _snug_number(box, _n(min(most, 100_000)))
    box.setFixedWidth(max(wide, box.fontMetrics().horizontalAdvance(_n(most)) + 40))
    return box


def _fit(box: QComboBox) -> QComboBox:
    """As wide as its longest choice (user 2026-12-29 "make sure the input boxes are as big as the biggest option")."""
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.ensurePolished()
    longest = max((box.fontMetrics().horizontalAdvance(box.itemText(i)) for i in range(box.count())), default=60)
    box.setFixedWidth(max(96, min(WORDS_W, longest + 52)))
    return box


def _plain(text: str) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.button_style(14, "6px 14px"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def get(box: QWidget) -> Any:
    if isinstance(box, QComboBox):
        return box.currentData()
    if isinstance(box, QCheckBox):
        return box.isChecked()
    if isinstance(box, (QSpinBox, QDoubleSpinBox)) or hasattr(box, "set_value"):
        return box.value()
    return box.text()


def put(box: QWidget, value: Any) -> None:
    if isinstance(box, QComboBox):
        at = box.findData(value)
        if at < 0 and value not in (None, ""):  # (one a later version made) still named, still kept
            box.addItem(str(value), value)
            at = box.count() - 1
        box.setCurrentIndex(max(0, at))
    elif isinstance(box, QCheckBox):
        box.setChecked(bool(value))
    elif isinstance(box, QDoubleSpinBox):
        box.setValue(float(value or 0))
    elif isinstance(box, QSpinBox):
        box.setValue(_whole(value))
    elif hasattr(box, "set_value"):
        box.set_value(value)
    else:
        box.setText(str(value or ""))
        if isinstance(box, QLineEdit):
            box.setCursorPosition(0)


def told(box: QWidget, fn) -> None:
    """fn() when the person (or load) changes it."""
    if isinstance(box, QComboBox):
        box.currentIndexChanged.connect(lambda _i: fn())
    elif isinstance(box, QCheckBox):
        box.toggled.connect(lambda _on: fn())
    elif isinstance(box, (QSpinBox, QDoubleSpinBox)):
        box.valueChanged.connect(lambda _v: fn())
    elif hasattr(box, "group"):
        box.group.idClicked.connect(lambda _i: fn())
    else:
        box.textChanged.connect(lambda _t: fn())


_SHEET: tuple[str, str] | None = None  # (the theme it's for, the sheet)


def cards_sheet() -> str:
    """The alert cards' look, set once on each page of cards (worked out once per theme)."""
    global _SHEET
    if _SHEET is None or _SHEET[0] != theme.RAISED:
        _SHEET = (theme.RAISED, f"#alertCard {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
                  f" border-radius: 12px; }} #alertCard:hover, #alertCard:focus {{ border-color: {theme.ACCENT};"
                  f" background: {theme.mix(theme.RAISED, theme.ACCENT, 0.14)}; }}"
                  f"#alertPic {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                  " border-radius: 8px; }"
                  f"#alertName {{ color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px;"
                  " background: transparent; border: none; }"
                  f"#alertNote {{ color: {theme.LABEL}; font-weight: 700; font-size: 12px; background: transparent;"
                  " border: none; }"
                  f'#alertNote[warn="true"] {{ color: {theme.WARN}; }}')
    return _SHEET[1]


def play_sheet() -> str:
    return theme.button_style(13, "0px") + theme.APPLY_COLORS


class AlertCard(QFrame):
    """One alert: its icon, a round Test, its switch, its name and a short word at the right."""

    clicked = Signal()

    def __init__(self, icon: str, name: str, on: bool, under: bool = False):
        """under: the short word on a line of its own, so a name someone typed has the whole width (Petal)."""
        from sprigcast.app.list_cards import Short
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.press_room import give_room

        super().__init__()
        self.setObjectName("alertCard")
        self.setFixedHeight(MINE_H if under else CARD_H)
        self.setMinimumWidth(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        # (Dew, build 16: Alerts' settings held 292 ms coming up) its look is one sheet on the page of cards
        # (CARDS_SHEET), not five of its own: 22 cards were 110 sheets read on every opening
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 11, 11, 10)
        box.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(8)
        picture = QLabel()
        picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        picture.setPixmap(icons.pixmap(icon, theme.TEXT_BRIGHT, 16, 2.0))
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        picture.setFixedSize(30, 30)
        picture.setObjectName("alertPic")
        self.play = QPushButton()
        self.play.setFixedSize(26, 28)
        self.play.setIcon(icons.icon("pack:play", PLAY_INK, 11))
        self.play.setIconSize(QSize(11, 11))
        self.play.setStyleSheet(play_sheet())  # (its own: the 3D finish is laid on by the button's own sheet, lift)
        self.play.setAutoDefault(False)
        self.play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play.setToolTip(tt("Test"))
        self.play.setAccessibleName(f"{tt('Test')} {name}")
        self.switch = Switch()
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.setChecked(on)
        self.switch.setAccessibleName(name)
        top.addWidget(picture)
        top.addStretch(1)
        top.addWidget(self.play)
        top.addWidget(self.switch)
        give_room(self.play)  # (a near miss opened the alert)
        box.addLayout(top)
        box.addStretch(1)
        foot = QVBoxLayout() if under else QHBoxLayout()
        foot.setSpacing(1 if under else 8)
        self.name = Short(name)
        self.name.setObjectName("alertName")
        self.note = QLabel()
        self.note.setObjectName("alertNote")
        for label in (self.name, self.note):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # (Dew, build 18: nothing said a tile opens) a gear at the right of its name; the whole tile lights up too
        gear = QLabel()
        gear.setObjectName("alertNote")
        gear.setPixmap(icons.pixmap("pack:gear", theme.LABEL, 13, 2.0))
        gear.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.gear = gear
        foot.addWidget(self.name, 1)
        if under:  # (Petal) a name someone typed keeps the whole line: the gear ends the line under it
            line = QHBoxLayout()
            line.addWidget(self.note, 1)
            line.addWidget(gear)
            foot.addLayout(line)
        else:
            foot.addWidget(self.note, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
            foot.addWidget(gear, 0, Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(foot)
        self.words, self.warned = name, False
        if under:
            self.setToolTip(name)  # (whole, where a long one is cut)
        self.say("")

    def say(self, note: str, warn: bool = False) -> None:
        self.note.setText(note)
        if warn != self.warned:
            self.warned = warn
            self.note.setProperty("warn", warn)
            if self.note.testAttribute(Qt.WidgetAttribute.WA_WState_Polished):
                self.note.style().unpolish(self.note)
                self.note.style().polish(self.note)
        self.note.setVisible(bool(note))
        self.setAccessibleName(f"{self.words}, {note}" if note else self.words)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class Tile(QFrame):
    """One version: its name, a green ring when it's the one below. A long name takes two lines."""

    clicked = Signal()

    def __init__(self, name: str, picked: bool, add: bool = False):
        super().__init__()
        self.setObjectName("versionTile")
        self.setMinimumHeight(TILE_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(name)
        self.picked = picked
        edge = f"1px dashed {theme.MUTED}" if add else f"2px solid {theme.ACCENT}" if picked else \
            f"1px solid {theme.EDGE_STRONG}"
        self.setStyleSheet(f"#versionTile {{ background: {'transparent' if add else theme.RAISED}; border: {edge};"
                           f" border-radius: 11px; }} #versionTile:hover, #versionTile:focus {{ border-color:"
                           f" {theme.ACCENT}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 3, 10, 3)
        lay.setSpacing(7)
        self.words = QLabel(name)
        self.words.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.words.setStyleSheet(f"color: {theme.ACCENT if add else theme.TEXT_BRIGHT}; font-weight: 800;"
                                 " font-size: 13px; background: transparent; border: none;")
        if add:
            plus = QLabel()
            plus.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            plus.setPixmap(icons.pixmap("plus", theme.ACCENT, 13, 2.0))
            plus.setStyleSheet("background: transparent; border: none;")
            lay.addStretch(1)
            lay.addWidget(plus)
            lay.addWidget(self.words)
            lay.addStretch(1)
        else:
            self.words.setWordWrap(True)
            self.words.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(self.words, 1)

    mouseReleaseEvent = AlertCard.mouseReleaseEvent  # noqa: N815
    keyPressEvent = AlertCard.keyPressEvent  # noqa: N815


# The page ------------------------------------------------------------------------------------------------------

class AlertsPage:
    """What the steps share: the settings, the Preview's alert and the foot's buttons."""

    def __init__(self, dialog):
        self.dialog = dialog
        self.al = _module(dialog._cls)
        self.v: dict[str, Any] = dialog._lazy_values
        for key in (av.VERSIONS, av.MINE):
            self.v[key] = list(dialog._kept.get(key) or [])
        self.steps: dict[str, Step] = {}
        self.earlier: dict[str, int] = {}  # an alert's Stays Up before its sound set it
        self.keys: dict[str, str] = {}  # My Alerts' hotkeys changed here, by the alert's id
        self._rewards: dict[str, list[tuple[str, str]]] = {}
        self.delete = QPushButton()
        self.delete.setStyleSheet(theme.REMOVE_PILL)
        self.delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete.setAutoDefault(False)
        self.delete.clicked.connect(lambda: self._foot_do("delete_open"))

    @property
    def duplicate(self) -> QPushButton:
        """The open step's Duplicate, beside its Back."""
        return (self.current() or next(iter(self.steps.values()))).duplicate

    def _foot_do(self, what: str) -> None:
        step = self.current()
        if step is not None:
            getattr(step, what)()

    # what's saved ---------------------------------------------------------------------------

    def settings(self) -> dict[str, Any]:
        d = self.dialog
        return {**d._cls.defaults, **d._kept, **d.values()}

    def versions(self, place: str, kind: str) -> list[dict[str, Any]]:
        return av.versions(self.v, place, kind)

    def replace(self, key: str, row: dict[str, Any]) -> None:
        self.v[key] = [row if r.get("id") == row["id"] else r for r in self.v[key]]

    def remove(self, key: str, row: dict[str, Any]) -> None:
        self.v[key] = [r for r in self.v[key] if r.get("id") != row["id"]]

    def rewards(self, place: str) -> list[tuple[str, str]]:
        if place not in self._rewards:
            from sprigcast import community

            try:
                self._rewards[place] = [(k, str(v)) for k, v in community.reward_choices(place) if k]
            except Exception:  # noqa: BLE001 (not signed in, or none made)
                log.info("alerts: rewards not listed", exc_info=True)
                self._rewards[place] = []
        return self._rewards[place]

    def hotkey(self, alert: str) -> str:
        if alert in self.keys:
            return self.keys[alert]
        return (getattr(self.dialog.collection, "hotkeys", None) or {}).get(f"alerts:play:{alert}", "")

    def key_changes(self) -> dict[str, str]:
        """{hotkey action: combo, "" to take it away}: the ones set here, and those of alerts deleted here."""
        gone = {str(r.get("id")) for r in self.dialog._kept.get(av.MINE) or [] if isinstance(r, dict)}
        gone -= {r["id"] for r in av.mine(self.v)}
        return {**{f"alerts:play:{i}": c for i, c in self.keys.items()}, **{f"alerts:play:{i}": "" for i in gone}}

    # the Preview ----------------------------------------------------------------------------

    def current(self) -> Step | None:
        stack = getattr(self.dialog, "step_stack", None)
        page = stack.currentWidget() if stack is not None else None
        return next((s for s in self.steps.values() if page is not None and page.isAncestorOf(s.frame)), None)

    def focus(self) -> None:
        """The Preview shows the open version, else the step's last or first alert."""
        step = self.current()
        self.show(step.ref() if step is not None else self.dialog.preview_focus or "twitch:follow")

    def show(self, ref: str | None) -> None:
        self.dialog.preview_focus = ref
        grab = getattr(self.dialog, "_grab", None)
        if grab is not None and hasattr(grab, "focus"):
            if ref != grab.focus and getattr(grab, "simulation", None):
                grab.simulate(None)  # another alert is picked: the one playing stops
            grab.focus = ref

    def test(self) -> None:
        """The alert in the Preview, played with everything set here, saved or not."""
        d = self.dialog
        # (row 38) with the Larger Preview open, the alert plays there
        view = getattr(d, "big_preview", None) or getattr(d, "preview", None)
        grab, ref = getattr(d, "_grab", None), d.preview_focus
        if view is None or grab is None or not ref or not hasattr(grab, "simulate"):
            return
        grab.show({**d._kept, **d.values()})
        grab.simulate(ref)
        view.play(grab.seconds())

    # the foot -------------------------------------------------------------------------------

    def foot(self) -> None:
        step = self.current()
        opened = step is not None and step.opened is not None
        version = opened and (step.mine or step.row is not None)
        self.delete.setVisible(bool(version))
        link = getattr(self.dialog, "ignore_link", None)
        if link is not None:
            link.setVisible(not opened)
        self.delete.setText(tt("Delete Alert" if opened and step.mine else "Delete Version"))

    def ready(self) -> None:
        """The pop-up is built, and what it showed is kept: Exact Bits become versions now, so Save writes both."""
        d = self.dialog
        mid = getattr(d, "mid_scroll", None)
        if mid is not None:  # one width on every page: the cards don't move as an alert opens or a tab is longer
            mid.keeps_room = True
            mid._bar_room()
        d.button_row.insertWidget(0, self.delete)
        stack = getattr(d, "step_stack", None)
        if stack is not None:
            stack.currentChanged.connect(self._moved)
        old = av.adopt(self.v)
        if old:
            self.v.update(old)
        for step in self.steps.values():
            step.deal()
        self.foot()
        self.focus()

    def _moved(self, _index: int) -> None:
        for step in self.steps.values():
            if step.opened is not None:
                step.back()
        self.foot()
        self.focus()


class Step:
    """One step: its cards, and the opened alert in the same place."""

    def __init__(self, page: AlertsPage, title: str, column: QVBoxLayout, frame: QWidget, head: QHBoxLayout,
                 inner: QVBoxLayout):
        from sprigcast.app import plugin_steps
        from sprigcast.app.event_list import BACK_ICON
        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.media_dialog import Choice

        al = self.al = page.al
        self.page, self.dialog, self.title, self.frame = page, page.dialog, title, frame
        self.mine = title == MINE_STEP
        self.place = "" if self.mine else next(p for p, name in al.PLACE_NAMES.items() if name == title)
        self.kinds = () if self.mine else al.PLACE_KINDS[self.place]
        self.opened: str | None = None  # the alert's kind, or an own alert's id
        self.row: dict[str, Any] | None = None  # the picked version (or the own alert); None: the everyday one
        self.last: str | None = None
        self.tab = HOW[0] if self.mine else "alert"
        self.boxes: dict[str, QWidget] = {}
        self.rows: dict[str, settings_parts.SetRow] = {}
        self.tabs: dict[str, QWidget] = {}
        self._filling = False

        self.words = frame.title_words
        self.words.setText(tt(MINE_STEP) if self.mine else tt("{place} Alerts", place=title))
        self.back_link = QPushButton()
        self.back_link.setObjectName("eventBack")
        self.back_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_link.setAutoDefault(False)
        self.back_link.setStyleSheet(
            f"#eventBack {{ background: transparent; border: none; padding: 3px 0px 0px 0px; text-align: left;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; }}"
            f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
        self.back_link.setFixedHeight(26)
        self.back_link.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT, BACK_ICON))
        self.back_link.setIconSize(QSize(BACK_ICON, BACK_ICON))
        self.back_link.clicked.connect(self.back)
        at = max(0, head.indexOf(self.words))
        head.insertWidget(at, self.back_link)
        self.duplicate = _plain("Duplicate")  # (Petal 01-02) beside Back: alone at the foot's left nothing said of what
        self.duplicate.setStyleSheet(theme.button_style(13, "0px 12px") + "QPushButton { min-height: 24px; }")
        self.duplicate.setFixedHeight(28)
        self.duplicate.clicked.connect(self.copy_open)
        self.duplicate.hide()
        head.insertWidget(at + 1, self.duplicate)
        self.after_back = QWidget()  # (the room right of them, only while an alert is open: the list's title has its own)
        self.after_back.hide()
        head.insertWidget(at + 2, self.after_back, 1)
        self.switch = Switch()
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.setAccessibleName(self.words.text())  # (the open alert's name, once one is)
        self.switch.toggled.connect(self._head_switch)
        head.addWidget(self.switch)

        self.cards_page, self.tiles_page = QWidget(), QWidget()
        for part in (self.cards_page, self.tiles_page):
            part.setStyleSheet("* { background: transparent; }" + cards_sheet())  # (a bare rule can't be followed by more)
            grid = QGridLayout(part)
            grid.setContentsMargins(0, 8, 0, 8)
            grid.setSpacing(10)
            for col in range(ACROSS):
                grid.setColumnStretch(col, 1)
            inner.addWidget(part)
        self.cards: dict[str, AlertCard] = {}
        self.tiles: list[Tile] = []

        self.pill = crisp_pill(Choice(((HOW,) if self.mine else ()) + TABS, self.tab, pill=True, stretch=False))
        self.pill.setStyleSheet(self.pill.styleSheet() + " #segmented QPushButton { padding: 2px 13px;"
                                " min-height: 18px; }")
        self.pill.layout().setContentsMargins(2, 2, 2, 2)
        self.pill.group.idClicked.connect(lambda _i: self.turn(self.pill.value()))
        self.use_on_all = _plain("Use on All Alerts")
        self.use_on_all.setStyleSheet(theme.button_style(12, "2px 12px"))
        self.use_on_all.setToolTip(tr("Every alert's words get this look: style, font, sizes and colors."))
        self.use_on_all.clicked.connect(self.copy_look)
        if self.mine:  # one panel: the tabs right under the alert's name
            self.panel = QWidget()
            self.panel.setStyleSheet("background: transparent;")
            self.home = QVBoxLayout(self.panel)
            self.home.setContentsMargins(0, 0, 0, 0)
            self.home.setSpacing(0)
            strip = QFrame()
            strip.setObjectName("alertTabs")
            strip.setStyleSheet(f"#alertTabs {{ background: transparent; border: none; border-bottom: 1px solid"
                                f" {theme.PANE_LINE}; }}")
            bar = QHBoxLayout(strip)
            bar.setContentsMargins(0, 2, 0, 8)
            self.home.addWidget(strip)
            inner.addWidget(self.panel)
        else:
            self.home = plugin_steps._next_panel(self.dialog, column, frame, "")
            self.panel = self.dialog.step_panels[frame][-1]
            self.panel.panel.title_words.hide()
            bar = self.panel.panel.title_head
        bar.insertWidget(0, self.pill)
        bar.insertStretch(1, 1)
        bar.addWidget(self.use_on_all)
        self._turn_page()

    # the cards ------------------------------------------------------------------------------

    def deal(self) -> None:
        """The cards, laid out again."""
        al, grid = self.al, self.cards_page.layout()
        while grid.count():
            card = grid.takeAt(0).widget()
            if card is not None:
                card.hide()
                card.deleteLater()
        self.cards = {}
        if self.mine:
            entries = [(r["id"], str(r.get("name") or tt("My Alert")), bool(r.get("on", True)))
                       for r in av.mine(self.page.v)]
        else:
            entries = [(k, tt(al.ALERT_NAMES[self.place][k]), bool(self.page.v.get(al.place_key(self.place, k, "on"))))
                       for k in self.kinds]
        for n, (which, name, on) in enumerate(entries):
            card = AlertCard(ICONS[MINE if self.mine else which], name, on, under=self.mine)
            card.clicked.connect(lambda w=which: self.open(w))
            card.play.clicked.connect(lambda _=False, w=which: self.play(w))
            card.switch.toggled.connect(lambda to, w=which: self._set_on(w, to))
            card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            card.customContextMenuRequested.connect(lambda at, w=which, c=card: self.menu(w).popup(c.mapToGlobal(at)))
            self.cards[which] = card
            grid.addWidget(card, *divmod(n, ACROSS))
        if self.mine and len(entries) < av.MOST_MINE:
            from sprigcast.app.list_cards import Card

            self.add_card = Card("", tt("Add"), empty=True)
            self.add_card.setFixedHeight(MINE_H)
            self.add_card.clicked.connect(self.add_mine)
            grid.addWidget(self.add_card, *divmod(len(entries), ACROSS))
        self.notes()

    def notes(self) -> None:
        """Each card's short word: how many versions, or what plays an own alert."""
        if self.mine:
            sprouted = _in_sprouts()
            for row in av.mine(self.page.v):
                word, key = av.word_of(row), self.page.hotkey(row["id"])
                said = f"!{word}" if word else QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText) \
                    if key else tt("Sprout") if str(row.get("name") or "").lower() in sprouted else ""
                self.cards[row["id"]].say(said or tt("Not Set"), warn=not said)
            return
        for kind, card in self.cards.items():
            n = 1 + len(self.page.versions(self.place, kind))
            card.say(tr("{n} versions").replace("{n}", _n(n)) if n > 1 else "")

    def menu(self, which: str):
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu(parent=self.frame)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction(tt("Test"), lambda: self.play(which))
        if self.mine:
            menu.addAction(tt("Duplicate"), lambda: self.copy_mine(which))
            menu.addSeparator()
            menu.addAction(tt("Delete"), lambda: self.delete_mine(which))
        return menu

    def play(self, which: str) -> None:
        self.last = which
        self.page.show(self.ref())
        self.page.test()

    def ref(self) -> str | None:
        """What the Preview plays: "twitch:cheer", "twitch:cheer:#<version>" or "mine:<id>"."""
        which = self.opened or self.last
        if self.mine:
            mine = av.mine(self.page.v)
            found = next((r for r in mine if r["id"] == which), mine[0] if mine else None)
            return f"{MINE}:{found['id']}" if found else None
        base = f"{self.place}:{which or self.kinds[0]}"
        return f"{base}:#{self.row['id']}" if self.opened and self.row is not None else base

    def _set_on(self, which: str, on: bool) -> None:
        if self.mine:
            row = next(r for r in av.mine(self.page.v) if r["id"] == which)
            self._keep_row({**row, "on": on})
        else:
            self.page.v[self.al.place_key(self.place, which, "on")] = on
        for box in (self.cards[which].switch, self.switch if self.opened == which else None):
            if box is not None and box.isChecked() != on:
                box.setChecked(on)

    def _head_switch(self, on: bool) -> None:
        if self.opened is not None and not self._filling:
            self._set_on(self.opened, on)

    # an alert open --------------------------------------------------------------------------

    def open(self, which: str) -> None:
        mid = getattr(self.dialog, "mid_scroll", None)
        if mid is not None and mid.steady:  # one height from here on: a longer tab scrolls, the pop-up doesn't jump
            mid.cap = min(mid.cap, max(mid.steady, 560))
        self.opened = self.last = which
        self.row = next((r for r in av.mine(self.page.v) if r["id"] == which), None) if self.mine else None
        self.tab = HOW[0] if self.mine else "alert"
        self.pill.set_value(self.tab)
        self._filling = True
        self.switch.setChecked(self.cards[which].switch.isChecked())
        self._filling = False
        self._title()
        self._deal_tiles()
        self._turn_page()
        self.load()

    def back(self) -> None:
        if self.mine and self.row is not None and not str(self.row.get("name") or "").strip():
            self._keep_row({**self.row, "name": tt("My Alert")})
        self.opened = self.row = None
        if self.mine:
            self.deal()
        else:
            self.notes()
        self._turn_page()

    def _title(self) -> None:
        name = str((self.row or {}).get("name") or "") if self.mine else self.cards[self.opened].words
        self.back_link.setText(f"{tt(self.title)} · {name}" if name else tt(self.title))
        self.switch.setAccessibleName(name)

    def _turn_page(self) -> None:
        opened = self.opened is not None
        self.cards_page.setVisible(not opened)
        self.tiles_page.setVisible(opened and not self.mine)
        self.panel.setVisible(opened)
        self.words.setVisible(not opened)
        self.back_link.setVisible(opened)
        self.duplicate.setVisible(opened)
        self.after_back.setVisible(opened)
        self.back_link.setToolTip(tr("Back to {list}").replace("{list}", self.words.text()))
        self.switch.setVisible(opened)
        self.page.foot()
        if self.page.steps:
            self.page.focus()
        self._refit()

    def _deal_tiles(self) -> None:
        grid = self.tiles_page.layout()
        while grid.count():
            old = grid.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        self.tiles = []
        if self.mine:
            return
        found = self.page.versions(self.place, self.opened)
        said = [tt(av.everyday_name(self.place, self.opened)), *names(found, dict(self.page.rewards(self.place)))]
        for n, (row, name) in enumerate(zip((None, *found), said)):
            same = row is None and self.row is None or None not in (row, self.row) and row["id"] == self.row["id"]
            tile = Tile(name, same)
            tile.clicked.connect(lambda r=row: self.pick(r))
            self.tiles.append(tile)
            grid.addWidget(tile, *divmod(n, ACROSS))
        if len(found) < av.MOST_VERSIONS:
            add = self.add_tile = Tile(tt("Add"), False, add=True)
            add.clicked.connect(self.add)
            grid.addWidget(add, *divmod(len(said), ACROSS))

    def pick(self, row: dict[str, Any] | None) -> None:
        """Another version: the tab stays where it is."""
        self.row = row
        self._deal_tiles()
        self.page.foot()
        self.page.focus()
        self.load()
        self._refit()

    def add(self) -> None:
        """A copy of the picked version, open, with the cursor on Plays When."""
        self._new(av.new_version(self.place, self.opened, self.parts()))

    def _new(self, row: dict[str, Any]) -> None:
        if len(self.page.versions(self.place, self.opened)) >= av.MOST_VERSIONS:
            return
        self.page.v[av.VERSIONS] = [*self.page.v[av.VERSIONS], row]
        self.tab = "alert"
        self.pill.set_value(self.tab)
        self.pick(row)
        rule = self.boxes.get("rule")
        if rule is not None and rule.isVisibleTo(self.frame):
            rule.setFocus()

    def copy_open(self) -> None:
        if self.mine:
            self.copy_mine(self.opened)
        elif self.row is None:
            self.add()
        else:
            self._new({**self.row, "id": av.new_id(), "set": self.parts()})

    def delete_open(self) -> None:
        if self.mine:
            self.delete_mine(self.opened)
        elif self.row is not None:
            self.page.remove(av.VERSIONS, self.row)
            self.pick(None)

    # your own alerts ------------------------------------------------------------------------

    def add_mine(self) -> None:
        if len(av.mine(self.page.v)) < av.MOST_MINE:
            self._open_new(av.new_mine(self.page.v, dict(self.al.MINE_PARTS)))

    def copy_mine(self, which: str) -> None:
        """The same alert again under its own name, without the command and hotkey only one can have."""
        row = next((r for r in av.mine(self.page.v) if r["id"] == which), None)
        if row is None or len(av.mine(self.page.v)) >= av.MOST_MINE:
            return
        taken = {str(r.get("name") or "").lower() for r in av.mine(self.page.v)}
        base, n = str(row.get("name") or tt("My Alert"))[:av.MOST_NAME - 3], 2
        while f"{base} {n}".lower() in taken:
            n += 1
        self._open_new({**row, "id": av.new_id(), "name": f"{base} {n}", "command": "", "set": dict(row.get("set") or {})})

    def _open_new(self, row: dict[str, Any]) -> None:
        self.page.v[av.MINE] = [*self.page.v[av.MINE], row]
        self.opened = None
        self.deal()
        self.open(row["id"])
        self.boxes["name"].setFocus()
        self.boxes["name"].selectAll()

    def delete_mine(self, which: str) -> None:
        row = next((r for r in av.mine(self.page.v) if r["id"] == which), None)
        if row is None:
            return
        self.page.remove(av.MINE, row)
        self.page.keys.pop(which, None)
        self.row = None
        self.last = None
        self.back()

    # the values -----------------------------------------------------------------------------

    def parts(self) -> dict[str, Any]:
        """Everything the open version is set to."""
        al, v = self.al, self.page.v
        if self.mine:
            out = {**al.MINE_PARTS, **((self.row or {}).get("set") or {})}
            out["show_for"] = out.get("show_for") or self._usual()
            return out
        return al.parts_of({**v, "show_for": self._usual()}, self.place, self.opened, self.row)

    def _usual(self) -> int:
        """How long an alert with no time of its own stays up."""
        return _whole(self.dialog.values().get("show_for"), 6) or 6

    def write(self, changed: dict[str, Any]) -> None:
        if self.opened is None or not changed:
            return
        if self.row is not None:
            self._keep_row({**self.row, "set": {**(self.row.get("set") or {}), **changed}})
            return
        al = self.al
        for part, value in changed.items():
            self.page.v[al.place_key(self.place, self.opened, part)] = value

    def _keep_row(self, row: dict[str, Any]) -> None:
        self.page.replace(av.MINE if self.mine else av.VERSIONS, row)
        if self.row is not None and self.row["id"] == row["id"]:
            self.row = row

    # the tabs -------------------------------------------------------------------------------

    def turn(self, tab: str) -> None:
        self.tab = tab
        self.load()
        self._refit()

    def load(self) -> None:
        """The open tab's boxes, made the first time, filled in for the open version."""
        if self.tab not in self.tabs:
            self._make(self.tab)
        for tab, holder in self.tabs.items():
            holder.setVisible(tab == self.tab)
        self.use_on_all.setVisible(self.tab == "text")
        self.use_on_all.setText(tt("Use on All Alerts"))
        self._filling = True
        try:
            parts = self.parts()
            parts = {**parts, **self._own_colors(parts),
                     "text_fill_color": parts["text_fill_color"] or self._text_ink(parts)}
            for part, box in self.boxes.items():
                if part in parts and part != "show_for":
                    put(box, parts[part])
            if self.tab == "alert":
                self._load_alert(parts)
            elif self.tab == HOW[0]:
                self._load_how()
            elif self.tab == "text":
                self.boxes["small"].set_value("own" if self._small_own(parts) else "same")
        finally:
            self._filling = False
        self._show_rows()

    def _make(self, tab: str) -> None:
        from sprigcast.app import plugin_steps

        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(settings_parts.ROW_GAP)
        self.tabs[tab] = holder
        self.home.addWidget(holder)
        self._box = box
        getattr(self, f"_make_{tab}")()
        for row in holder.findChildren(QWidget, "setRow"):
            row.setStyleSheet(row.styleSheet() + " QFrame#setRow { border: none; background: transparent; }")
        plugin_steps.panel_rows(self.panel)
        plugin_steps._even_rows(holder)
        plugin_steps._even_units(holder)
        self._align(holder)

    @staticmethod
    def _align(holder: QWidget) -> None:
        """Every unit ("%", "s", "Bits") one width, so the number boxes stand in one line."""
        units, alone = [], []
        for box in holder.findChildren(QAbstractSpinBox):
            row = box.parentWidget()
            lay = row.layout()
            last = lay.itemAt(lay.count() - 1).widget() if lay is not None and lay.count() > 1 else None
            while row is not None and row.objectName() != "setRow":
                row = row.parentWidget()
            if isinstance(last, QLabel) and last not in units and row is not None and not row.isHidden():
                units.append(last)
                if box.width() < 90:
                    alone.append(box)
        for box in alone:
            box.setFixedWidth(max(b.width() for b in alone))
        for unit in units:
            unit.ensurePolished()
        widest = max((u.fontMetrics().horizontalAdvance(u.text()) for u in units), default=0) + 4
        for unit in units:
            unit.setFixedWidth(widest)
            unit.setProperty("snug", True)

    def _row(self, name: str, label: str, control: QWidget, lay: QVBoxLayout | None = None) -> settings_parts.SetRow:
        row = self.rows[name] = settings_parts.SetRow(tt(label), control)
        (lay or self._box).addWidget(row)
        return row

    def _part(self, part: str, wide: int = 0) -> QWidget:
        """The pop-up's own control for one part (made as Twitch's Follow has it), written to the open version."""
        al, d = self.al, self.dialog
        key = al.place_key("twitch", "follow", part)
        usual = "" if part in OWN_COLORS else d._cls.defaults[key]  # (a color of its own can be cleared again)
        widget = d._field(key, usual, usual)
        box = self.boxes[part] = dict.pop(d.fields, key)
        told(box, lambda: self._changed(part))
        if isinstance(widget, QComboBox):
            _fit(widget)
        elif wide:
            if part.endswith("color"):  # (its empty words whole: "Color del estilo")
                empty = tr(d.placeholders.get(key, ""))
                wide = max(wide, widget.fontMetrics().horizontalAdvance(empty) + 62)
            widget.setFixedWidth(wide)
        return widget

    def _changed(self, part: str) -> None:
        if self._filling:
            return
        value = get(self.boxes[part])
        if part in OWN_COLORS:
            self.write(self._own_color(part, value))
        elif part == "text_fill_color":  # (an older own text color goes with it, or it would come back)
            self.write({part: value, "text_color": ""})
        else:
            self.write({part: value})
        if part in ("media", "layout", "scene", "text_shadow_size", "sub_shadow_size", "effect"):
            self._show_rows()
            self._refit()

    def _own_color(self, part: str, value: str) -> dict[str, Any]:
        """Card Color or Accent Color of the alert's own; with none left, it follows the look every alert has."""
        now = {**self._own_colors(self.parts()), part: value}
        return {**now, "own_look": any(now.values()) or bool(self._text_ink(self.parts()))}

    def _own_colors(self, parts: dict[str, Any]) -> dict[str, str]:
        """The colors it has of its own, "" for the look's (the old untouched purple never counted)."""
        if not parts.get("own_look"):
            return dict.fromkeys(OWN_COLORS, "")
        card, accent = (str(parts.get(p) or "") for p in OWN_COLORS)
        return dict(zip(OWN_COLORS, (card, "" if accent.lower() in self.al.OLD_PURPLE else accent)))

    def _text_ink(self, parts: dict[str, Any]) -> str:
        """An older own text color, still in use while Text Color is empty."""
        old = str(parts.get("text_color") or "")
        return old if parts.get("own_look") and old.lower() != self.al.LOOK_DEFAULTS["text_color"] else ""

    def _staged(self, parts: dict[str, Any]) -> bool:
        """Drawn as a picture with big words or a moving scene, not as the card."""
        return bool(parts["scene"]) or bool(parts["media"]) and parts["layout"] != "card"

    def _make_alert(self) -> None:
        al = self.al
        if not self.mine:
            self.boxes["rule"] = rule = combo(9)
            self.amount = _spin(1, 1_000_000, 70)
            self.amount_unit = _unit("")
            self.amount_unit.setObjectName("")  # (not a lone number's: its row holds the rule too)
            self.tier, self.reward = combo(9), combo(9)
            for value, name in av.TIERS:
                self.tier.addItem(tt(name), value)
            _fit(self.tier)
            for name in av.RULE_NAMES.values():
                rule.addItem(tt(name))
            _fit(rule)
            for box in (self.tier, self.reward, self.amount_unit):  # (one of them at a time, so all on one line)
                box.hide()
            self.reward.setToolTip(tr("Make rewards in Tools › Chat › Rewards, then pick one here."))
            self._row("when", "Plays When", _line(rule, self.amount, self.tier, self.reward, self.amount_unit, gap=8))
            told(rule, self._rule_changed)
            for box in (self.amount, self.tier, self.reward):
                told(box, self._value_changed)
            self.fewest = _spin(1, 100_000)
            self.fewest_unit = _unit("Bits")
            self.fewest_unit.setObjectName("")
            self._row("fewest", "Fewest Bits", _line(self.fewest, self.fewest_unit, gap=12))
            told(self.fewest, self._fewest_changed)
        self._row("text", "Message", self._part("text", WORDS_W))
        self._row("sub_text", "Small Message", self._part("sub_text", WORDS_W))
        self._row("sound", "Sound", self._sound_row())
        self._row("volume", "Volume", self._part("volume"))
        self.boxes["show_for"] = stay = _spin(2, int(al.SOUND_MOST_S))
        self._row("show_for", "Stays Up", _line(stay, _unit("s"), gap=12))
        told(stay, self._stay_changed)
        # (user 2026-12-31) a celebration over the whole canvas while it shows, drawn by the Alert Effects sprig
        self._row("effect", "Effect", self._part("effect"))
        self._row("effect_sound", "Effect Sound", self._part("effect_sound"))

    # Plays When

    def _load_alert(self, parts: dict[str, Any]) -> None:
        if not self.mine:
            kind, row = self.opened, self.row
            rules = av.rules_for(self.place, kind)
            rule = self.boxes["rule"]
            rule.clear()
            for name in rules:
                rule.addItem(tt(av.RULE_NAMES[name]), name)
            _fit(rule)
            self.rows["when"].setVisible(row is not None and rules != ("random",))
            if row is not None:
                put(rule, row["rule"])
                self._load_value()
            fewest = {"cheer": ("min_bits", "Fewest Bits", "Bits"),
                      "raid": ("min_raid", "Fewest Raiders", "raiders")}.get(kind) if self.place == "twitch" else None
            self.rows["fewest"].setVisible(row is None and fewest is not None)
            if fewest is not None:
                self.fewest_key = fewest[0]
                self.rows["fewest"].label.setText(tt(fewest[1]))
                self.fewest_unit.setText(tr(fewest[2]))
                self.fewest.setValue(_whole(self.page.v.get(fewest[0]), 1) or 1)
        self._sound = str(parts.get("sound") or "")
        self._long = self._length(self._sound)
        stay = self.boxes["show_for"]
        stay.setMinimum(max(2, min(stay.maximum(), self._long)))
        stay.setValue(_whole(parts.get("show_for"), 6))
        self._sound_words()
        self._align(self.tabs["alert"])
        stay.setFixedWidth(self.boxes["volume"].width())

    def _load_value(self) -> None:
        """Beside the rule: its number, its tier or its reward."""
        rule, value = self.row["rule"], self.row.get("value")
        amount = rule in av.AMOUNTS
        self.amount.setVisible(amount)
        self.amount_unit.setVisible(amount)
        self.tier.setVisible(rule == "tier")
        self.reward.setVisible(rule == "reward")
        if amount:
            unit = CHEER_UNITS.get(self.place, "Bits") if self.opened == "cheer" else UNITS.get(self.opened, "")
            self.amount_unit.setText(tr(unit))
            self.amount.setValue(_whole(value, 1) or 1)
        elif rule == "tier":
            put(self.tier, str(value or "1"))
        elif rule == "reward":
            self.reward.clear()
            self.reward.addItem(tt("Pick a Reward"), "")
            for key, name in self.page.rewards(self.place):
                self.reward.addItem(name, key)
            put(self.reward, str(value or ""))
            _fit(self.reward)
            from sprigcast.app import shown_places

            shown_places.lock(self.reward, self.place)

    def _rule_changed(self) -> None:
        if self._filling or self.row is None:
            return
        rule = self.boxes["rule"].currentData()
        old = self.row.get("value")
        if rule in av.AMOUNTS:
            first = av.new_version(self.place, self.opened, {})
            value = _whole(old) if self.row["rule"] in av.AMOUNTS else _whole(first["value"], 1)
        else:
            value = {"tier": "1", "reward": ""}.get(rule, "")
        self._keep_row({**self.row, "rule": rule, "value": value or ("" if rule not in av.AMOUNTS else 1)})
        self._filling = True
        self._load_value()
        self._filling = False
        self._align(self.tabs["alert"])
        self._deal_tiles()

    def _value_changed(self) -> None:
        if self._filling or self.row is None:
            return
        rule = self.row["rule"]
        value = get(self.amount if rule in av.AMOUNTS else self.tier if rule == "tier" else self.reward)
        self._keep_row({**self.row, "value": value})
        self._deal_tiles()

    def _fewest_changed(self) -> None:
        if not self._filling:
            self.page.v[self.fewest_key] = self.fewest.value()

    # Sound and Stays Up

    def _sound_row(self) -> QWidget:
        from sprigcast.app.event_list import choose_file

        widget = self._part("sound")
        choose_file("follow_sound", widget)
        self.sound_pick = widget.choose
        self.sound_pick.setMaximumWidth(WORDS_W - 40)
        self.boxes["sound"].textChanged.connect(lambda _t: self._sound_changed())
        self.hear = QPushButton(tt("Play"))
        self.hear.setObjectName("eventPlay")
        self.hear.setStyleSheet(theme.button_style(14, "6px 14px") + theme.APPLY_COLORS)
        self.hear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hear.setAutoDefault(False)
        self.hear.setToolTip(tr("Hear this sound"))
        self.hear.clicked.connect(self._hear)
        return _line(widget, self.hear)

    def _length(self, path: str) -> int:
        """The whole seconds a sound needs, 0 for none."""
        return math.ceil(self.al.sound_seconds(path)) if path else 0

    def _sound_words(self) -> None:
        """"Big Horns.mp3 · 12 s", its middle cut when the name is long, never its length."""
        path = self.boxes["sound"].text().strip()
        if path:
            tail = f" · {_n(self._long)} {tr('s')}" if self._long else ""
            fm = self.sound_pick.fontMetrics()
            room = self.sound_pick.maximumWidth() - 36 - fm.horizontalAdvance(tail)
            self.sound_pick.setText(fm.elidedText(Path(path).name, Qt.TextElideMode.ElideMiddle, room) + tail)
        self.hear.setVisible(bool(path))
        self.hear.setEnabled(Path(path).is_file() if path else False)

    def _sound_changed(self) -> None:
        """A sound writes its length into Stays Up (user 2026-12-29 "so it plays all the way through"); a short ding
        never makes it shorter, and taking the sound away puts the earlier number back."""
        if self._filling:
            return
        path = self.boxes["sound"].text().strip()
        had, stay, ref = self._long, self.boxes["show_for"], self.ref()
        now = stay.value()
        before = self.page.earlier.pop(ref, self._usual() if had and now == had else now)
        self._sound, self._long = path, self._length(path)
        if self._long:
            self.page.earlier[ref] = before
        self._filling = True
        stay.setMinimum(max(2, min(stay.maximum(), self._long)))
        stay.setValue(max(before, self._long))
        self._filling = False
        self._sound_words()
        if stay.value() != now:
            self.write({"show_for": stay.value()})

    def _stay_changed(self) -> None:
        if not self._filling:
            self.page.earlier.pop(self.ref(), None)
            self.write({"show_for": self.boxes["show_for"].value()})

    def _hear(self) -> None:
        from sprigcast.app.needs_you_alert import play_file_to_me

        path = self.boxes["sound"].text().strip()
        if Path(path).is_file():
            play_file_to_me(path, max(0.0, min(1.0, self.boxes["volume"].value() / 100)), None)

    # Picture

    def _make_picture(self) -> None:
        from sprigcast.app.event_list import choose_file

        media = self._part("media")
        choose_file("follow_media", media)
        self._row("media", "GIF, Picture or Video", media)
        self._row("media_size", "Picture Size", self._part("media_size"))
        self._row("layout", "Layout", self._part("layout"))
        for part in ("text_at", "text_place"):  # Card on Picture's, and Text Over Picture's
            self._row(part, "Text At", self._pills(part, self.al.TEXT_AT))
        for name, label in (("picture", "Picture At"), ("text", "Text At")):
            made = []
            for axis in ("x", "y"):
                self.boxes[f"{name}_{axis}"] = box = _spin(0, 100, 54)
                told(box, lambda p=f"{name}_{axis}": self._changed(p))
                made += [_axis(axis.upper()), box]
            self._row(f"{name}_xy", label, _line(*made, gap=8))
        self._row("scene", "Moving Scene", self._part("scene"))
        self._row("card_color", "Card Color", self._part("card_color", COLOR_W))
        self._row("accent_color", "Accent Color", self._part("accent_color", COLOR_W))

    def _pills(self, part: str, choices) -> QWidget:
        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.media_dialog import Choice

        pill = self.boxes[part] = crisp_pill(Choice(choices, None, pill=True, stretch=False))
        told(pill, lambda: self._changed(part))
        return pill

    # Text

    def _make_text(self) -> None:
        self._row("text_style", "Text Style", self._part("text_style"))
        self._row("text_font", "Font", self._part("text_font"))
        self._row("text_size", "Text Size", self._part("text_size"))
        self._row("text_fill_color", "Text Color", self._part("text_fill_color", COLOR_W))
        self._row("text_edge", "Outline", self._with_number("text_edge_color", "text_edge_size", "%"))
        self._row("text_shadow", "Shadow", self._with_number("text_shadow_color", "text_shadow_size", "px"))
        self._row("text_shadow_soft", "Shadow Softness", self._number("text_shadow_soft", "px"))
        self.boxes["small"] = small = self._small_pill()
        self._row("small", "Small Message", small)
        self._row("sub_font", "Font||small message", self._part("sub_font"))
        self._row("sub_size", "Text Size||small message", self._part("sub_size"))
        self._row("sub_fill_color", "Text Color||small message", self._part("sub_fill_color", COLOR_W))
        self._row("sub_edge", "Outline||small message", self._with_number("sub_edge_color", "sub_edge_size", "%"))
        self._row("sub_shadow", "Shadow||small message", self._with_number("sub_shadow_color", "sub_shadow_size", "px"))
        self._row("sub_shadow_soft", "Shadow Softness||small message", self._number("sub_shadow_soft", "px"))
        for name in ("sub_font", "sub_size", "sub_fill_color", "sub_edge", "sub_shadow", "sub_shadow_soft"):
            self.rows[name].label.setContentsMargins(18, 0, 0, 0)  # they belong to the row over them

    def _number(self, part: str, unit: str) -> QWidget:
        """A part's number alone, typed (its slider would only crowd the row)."""
        least, most, step, _suffix = self.al.STAGE_RANGES[part]
        self.boxes[part] = box = _spin(int(least), int(most), 54)
        box.setSingleStep(int(step))
        told(box, lambda: self._changed(part))
        return _line(box, _unit(unit), gap=8)

    def _with_number(self, colour: str, number: str, unit: str) -> QWidget:
        return _line(self._part(colour, COLOR_W), self._number(number, unit))

    def _small_pill(self) -> QWidget:
        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.media_dialog import Choice

        pill = crisp_pill(Choice((("same", "Same||small message"), ("own", "Own||small message")), "same", pill=True,
                                 stretch=False))
        pill.group.idClicked.connect(lambda _i: self._small_picked())
        return pill

    def _small_own(self, parts: dict[str, Any]) -> bool:
        usual = self.al.STAGE_DEFAULTS
        return any(parts.get(p, usual[p]) != usual[p] for p in SMALL)

    def _small_picked(self) -> None:
        """Own starts looking just like Message; Same goes back to following it."""
        if self._filling:
            return
        usual, parts = self.al.STAGE_DEFAULTS, self.parts()
        if self.boxes["small"].value() == "own":
            self.write({"sub_match": False, **{p: parts[q] for p, q in SMALL_FROM.items()}})
        else:
            self.write({p: usual[p] for p in SMALL})
        self.load()
        self._refit()

    def copy_look(self) -> None:
        """This version's words' look onto every alert, every version and each of My Alerts."""
        al, v, parts = self.al, self.page.v, self.parts()
        look = {p: parts[p] for p in LOOK_PARTS}
        look.update(text_fill_color=parts["text_fill_color"] or self._text_ink(parts), text_color="")
        for place, kind in al._ALL:
            for part, value in look.items():
                key = al.place_key(place, kind, part)
                if key in self.dialog._cls.defaults:
                    v[key] = value
        for key in (av.VERSIONS, av.MINE):
            v[key] = [{**r, "set": {**(r.get("set") or {}), **look}} if isinstance(r, dict) else r for r in v[key]]
        if self.row is not None:
            self.row = next((r for r in v[av.MINE if self.mine else av.VERSIONS] if r.get("id") == self.row["id"]),
                            self.row)
        self.use_on_all.setText(tt("Copied"))
        QTimer.singleShot(1600, self.use_on_all, lambda: self.use_on_all.setText(tt("Use on All Alerts")))

    # Motion

    def _make_motion(self) -> None:
        self._row("comes", "Comes In", self._part("comes"))
        self._row("text_anim", "Text Animation", self._part("text_anim"))
        self._row("text_delay", "Text Delay", self._part("text_delay"))

    # How It Plays

    def _make_how(self) -> None:
        from sprigcast.app.audio_page import KeyBox

        self.boxes["name"] = name = QLineEdit()
        name.setStyleSheet(FIELD_STYLE)
        name.setMaxLength(av.MOST_NAME)
        name.setFixedWidth(220)
        self._row("name", "Name", name)
        self.boxes["who"] = who = combo(9)
        for value in av.WHO:
            who.addItem(tt(WHO_NAMES[value]), value)
        _fit(who)
        self.boxes["command"] = command = QLineEdit()
        command.setStyleSheet(FIELD_STYLE)
        command.setMaxLength(31)
        command.setFixedWidth(140)
        command.setPlaceholderText("!hype")
        self._row("command", "Chat Command", _line(who, command))
        self.boxes["hotkey"] = key = KeyBox()
        key.setStyleSheet(FIELD_STYLE)
        key.ensurePolished()
        words = max((key.placeholderText(), tr("Press a key")), key=key.fontMetrics().horizontalAdvance)
        key.setFixedWidth(max(140, key.fontMetrics().horizontalAdvance(words) + 34))
        self.no_key = QPushButton()
        theme.make_cross(self.no_key, 26)
        self.no_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.no_key.setAutoDefault(False)
        self.no_key.setToolTip(tr("Clear this hotkey"))
        self.no_key.clicked.connect(lambda _=False: key.clear())
        self._row("hotkey", "Hotkey", _line(self.no_key, key))
        self.boxes["wait"] = wait = _spin(0, 3600)
        self._row("wait", "Wait Between Uses", _line(wait, _unit("s"), gap=8))
        self.taken: dict[str, QLabel] = {}
        for row, words in (("command", "Another alert already uses this command."),
                           ("hotkey", "Something else already uses this hotkey.")):
            self.taken[row] = hint = QLabel(tr(words))
            hint.setStyleSheet(f"color: {theme.WARN};")
            self.rows[row].take_hint(hint)
            hint.hide()
        for part in ("name", "who", "command", "wait"):
            told(self.boxes[part], lambda p=part: self._how_changed(p))
        key.keySequenceChanged.connect(lambda _s: self._key_changed())

    def _load_how(self) -> None:
        for part, usual in (("name", ""), ("who", "everyone"), ("command", ""), ("wait", 30)):
            put(self.boxes[part], self.row.get(part, usual))
        word = av.word_of(self.row)
        self.boxes["command"].setText(f"!{word}" if word else "")
        self.boxes["hotkey"].setKeySequence(QKeySequence(self.page.hotkey(self.row["id"])))
        self._taken()

    def _how_changed(self, part: str) -> None:
        if self._filling or self.row is None:
            return
        value = get(self.boxes[part])
        self._keep_row({**self.row, part: value.strip() if isinstance(value, str) else value})
        if part == "name":
            self._title()
        elif part == "command":
            self._taken()

    def _key_changed(self) -> None:
        if not self._filling and self.row is not None:
            self.page.keys[self.row["id"]] = self.boxes["hotkey"].keySequence().toString()
            self._taken()

    def _taken(self) -> None:
        word, key = av.word_of(self.row), self.page.hotkey(self.row["id"])
        others = [r for r in av.mine(self.page.v) if r["id"] != self.row["id"]]
        self.taken["command"].setVisible(bool(word) and any(av.word_of(r) == word for r in others))
        mine = f"alerts:play:{self.row['id']}"
        saved = {**(getattr(self.dialog.collection, "hotkeys", None) or {}), **self.page.key_changes()}
        self.taken["hotkey"].setVisible(bool(key) and any(c == key and a != mine for a, c in saved.items()))
        self.no_key.setVisible(bool(key))

    # what shows ------------------------------------------------------------------------------

    def _show_rows(self) -> None:
        """Rows that hang on another only show when they apply."""
        parts = self.parts()
        media, layout, staged = bool(parts["media"]), parts["layout"], self._staged(parts)
        own = "small" in self.boxes and self.boxes["small"].value() == "own"
        shown = {"media_size": media, "layout": media, "text_at": media and layout == "card",
                 "text_place": staged and layout == "over", "picture_xy": media and layout == "manual",
                 "text_xy": staged and layout == "manual", "text_shadow_soft": _whole(parts["text_shadow_size"]) > 0,
                 **{r: own for r in ("sub_font", "sub_size", "sub_fill_color", "sub_edge", "sub_shadow")},
                 "sub_shadow_soft": own and _whole(parts["sub_shadow_size"]) > 0,
                 "effect_sound": bool(parts.get("effect"))}
        if not staged:  # the card: only what changes it
            shown.update(dict.fromkeys((r for r in self.rows if r.startswith("sub_") and r != "sub_text"), False),
                         text_shadow_soft=False)
        shown.update(text_edge=staged, text_shadow=staged, small=staged, card_color=not staged, accent_color=not staged)
        if "text_style" in self.boxes:
            self.boxes["text_style"].setItemText(0, tt("Match the Scene" if staged else "Match the Look"))
        self._motion_tab(staged)
        for name, on in shown.items():
            if name in self.rows:
                self.rows[name].setVisible(on)

    def _motion_tab(self, staged: bool) -> None:
        """Motion moves a picture, a scene and big words; the card has its own entrance."""
        self.pill.chip("motion").setVisible(staged)
        if not staged and self.tab == "motion":
            self.pill.set_value("alert")
            self.turn("alert")

    def _refit(self) -> None:
        from sprigcast.app import plugin_steps

        for part in (self.cards_page, self.tiles_page, self.panel, self.frame,
                     getattr(self.dialog, "step_stack", None)):
            if part is not None:
                part.updateGeometry()
        if hasattr(self.dialog, "step_page"):
            QTimer.singleShot(0, self.dialog, lambda: plugin_steps._fit_height(self.dialog))


def _in_sprouts() -> set[str]:
    """The alerts a Sprout plays, by name."""
    try:
        from sprigcast import sprouts

        return {str(s.get("alert") or "").strip().lower() for sprout in sprouts.all_sprouts()
                for s in sprouts.every_step(sprout.get("do") or []) if s.get("kind") == "alert"}
    except Exception:  # noqa: BLE001 (a card's small word never stops the page)
        log.info("alerts: the Sprouts couldn't be read", exc_info=True)
        return set()


def of(dialog) -> AlertsPage | None:
    return getattr(dialog, "alerts_page", None)


def build(dialog, title: str, column, frame, head, inner) -> Step:
    page = of(dialog)
    if page is None:
        page = dialog.alerts_page = AlertsPage(dialog)
    page.steps[title] = Step(page, title, column, frame, head, inner)
    return page.steps[title]
