"""Tools → Plugin store: the plugin store, and the plugins you added yourself.

(user 2026-12-09 "make the plugin store look more like a digital store", "card 3 or 4 columns") a search, category
picks, a featured banner, then a grid of cards: a picture (the plugin's own tile on its colour), its name, what it
adds, one line about it and one pill (Add, Remove, Sign In or Update). A click on a card opens its page: everything
about it, what's new and the same pills. Adding loads it at once, so it shows up under + → Plugins without a
restart. Nothing made up: no prices, ratings or download counts.
"""

from __future__ import annotations

import logging
from pathlib import Path

import datetime

from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

from sprigcast import plugin_store
from sprigcast.app import message as msgbox
from sprigcast.app import a11y
from sprigcast.app import card, pop_look, theme
from sprigcast.app.card import SECTION_STYLE, CardWindow, section_title
from sprigcast.plugins import PluginReport
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

HOLD_ON_AIR = "plugins/hold_on_air"

# The store's shelves: (value, label) as the category picks show them; "added" is what you've added already.
# (user 2026-12-27) no Effects shelf: the filter plugins are built in, in every leaf's Filters list
CATEGORIES = (("all", "All"), ("overlays", "Overlays"), ("community", "Chat && Community"), ("clips", "Clips"),
              ("added", "Added"))
COMMUNITY = {"acorn_toss", "alerts", "chat_walkers", "critter_battles", "critter_catch", "emote_wall", "fan_crown", "first_five",
             "roll_call", "punishments", "pinned", "points_games", "word_count", "video_requests", "text_to_speech", "live_count",
             "wheel_puzzle"}
CLIPS = {"instant_replay", "clip_player", "snap"}
NARROW_WINDOW = 1180  # (Petal set 5) under it the Chat & Community pick says "Chat"
# (a few the store shows first in its banner, one a day; an update waiting always goes first)
FEATURED = ("alerts", "chat_walkers", "critter_catch", "goal_tracker", "live_captions", "video_requests",
            "text_to_speech", "first_five")
# (Petal 12-27, the Plugins cards) each plugin its own line icon: these shared one with another plugin
OWN_ICONS = {"fan_crown": ("crown", "amber"), "points_games": ("dice", "violet"), "wheel_puzzle": ("wheel", "magenta"),
             "pond_cast": ("fish", "blue"), "goal_tracker": ("trophy", "amber"), "critter_bingo": ("grid", "lime"),
             "critter_battles": ("swords", "rose"), "sponsors": ("ribbon", "orange"),
             "roll_call": ("checklist", "teal"), "critter_faces": ("smile", "teal"),
             "canopy_quiz": ("quiz", "blue")}
KIND_OF_ID = {"slide_show": "slideshow"}  # a plugin whose leaf kind isn't its id


def category(plugin) -> str:
    return "community" if plugin.id in COMMUNITY else "clips" if plugin.id in CLIPS else "overlays"


def tile_of(plugin) -> tuple[str, str]:
    """(the pack's icon, its tile colour) for a store plugin, read without loading it."""
    if plugin.id in OWN_ICONS:
        return OWN_ICONS[plugin.id]
    from sprigcast.app.build_stage import KIND_TILES, PLUGIN_TILE

    return KIND_TILES.get(KIND_OF_ID.get(plugin.id, plugin.id), PLUGIN_TILE)


def featured(plugins: list, versions: dict | None, today: datetime.date | None = None):
    """The banner's plugin: one with an update waiting, else today's pick from FEATURED (None: an empty store)."""
    ids = {p.id: p for p in plugins}
    for plugin in plugins:
        have = (versions or {}).get(plugin.id)
        if have is not None and have < plugin.version:
            return plugin, "Update Ready"
    picks = [ids[i] for i in FEATURED if i in ids] or list(plugins)
    if not picks:
        return None, ""
    day = (today or datetime.date.today()).toordinal()
    return picks[day % len(picks)], "Featured"


def picture(plugin, height: int, big: int) -> QLabel:
    """A card's picture: the plugin's own tile, big, on a wash of its colour (drawn once, no files read)."""
    from sprigcast.app import icon_pack

    name, kind = tile_of(plugin)
    light, mid, dark = icon_pack.TILE.get(kind, icon_pack.TILE["green"])
    label = QLabel()
    label.setObjectName("storePicture")
    label.setFixedHeight(height)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    def rgba(hex_colour: str, alpha: float) -> str:  # (Qt reads #rrggbbaa as #aarrggbb: spelled out instead)
        r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
        return f"rgba({r}, {g}, {b}, {alpha})"

    label.setStyleSheet(
        f"#storePicture {{ border-radius: 14px; border: 1px solid {rgba(mid, 0.6)};"
        f" background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {rgba(light, 0.30)}, stop:1 {rgba(dark, 0.45)}); }}")
    from sprigcast.app.menu_look import line_mark

    line_mark(label, name, round(big * 0.75))  # (user 12-27 "the simple ones") a plain line icon on the wash
    return label


def small_tile(plugin, size: int) -> QLabel:
    """The plugin's plain line icon (user 12-27 "the simple ones"), in a box `size` px square."""
    from sprigcast.app.menu_look import line_mark

    name, _kind = tile_of(plugin)
    label = QLabel()
    label.setFixedSize(size, size)
    line_mark(label, name, max(16, round(size * 0.62)))
    label.setStyleSheet("background: transparent;")
    return label


def shelf_name(shelf: str) -> str:
    return tt(dict(CATEGORIES).get(shelf, "").replace("&&", "&"))


def hold_on_air() -> bool:
    """Tools → Plugin store: an Update pressed while live or recording waits until both stop (on unless switched off)."""
    return QSettings().value(HOLD_ON_AIR, True, type=bool)


def _hint(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setObjectName("storeHint")  # styled by the page (PAGE_STYLE)
    return label


def _card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("storeCard")
    box = QVBoxLayout(card)
    box.setContentsMargins(28, 22, 28, 24)
    box.setSpacing(14)
    if title:
        box.addWidget(section_title(tr(title)))
    return card, box


# The whole page's look in one style sheet, picked by object names and properties: each row had six style sheets
# of its own (its card, name, tag, note and two pills, then the pill's again), and the store's cards were 333 ms of
# the PC's open while live (2026-11-18).
# (V1 pass, user 2026-12-03) section cards with their edge, rows that stand off them, names bold, notes in the
# label colour (never the faded grey), a lit tag, and the app's raised pills: Add and Update green, Remove red.
# The flat look's shared values (Bramble's PR 2356 adds them to theme; the same mixes until it lands)
_PANE_FILL = getattr(theme, "PANE_FILL", theme.PANEL)
_PANE_LINE = getattr(theme, "PANE_LINE", theme.mix(theme.EDGE_STRONG, theme.CARD_EDGE, 0.55))
_PANE_TITLE = getattr(theme, "PANE_TITLE", theme.mix(theme.PANEL, theme.RAISED, 0.6)
                      if theme.luminance(theme.PANEL) < 0.5 else theme.mix(theme.PANEL, _PANE_LINE, 0.18))


def _flat_part(pane: QVBoxLayout, title: str | None = None) -> QVBoxLayout:
    """One part of a flat pane: its tinted title bar (if any), then its rows with even room round them."""
    if title:
        bar = QLabel(tt(title))
        bar.setObjectName("storeBar")
        pane.addWidget(bar)
        part = QFrame()
        part.setObjectName("storeFlatBody")
    else:
        part = QFrame()
        part.setObjectName("storeFlatPart")
    box = QVBoxLayout(part)
    box.setContentsMargins(16, 12, 16, 14)
    box.setSpacing(6)
    pane.addWidget(part)
    return box


PAGE_STYLE = (
    SECTION_STYLE.replace("sectionCard", "storeCard")
    # (0.8 flat, Petal set 5) a plugin is a flat cell of a grid split by lines, not a card
    + f"#storeRow {{ background: transparent; border: none; border-bottom: 1px solid {_PANE_LINE};"
    f" border-radius: 0px; }}"
    f'#storeRow[edge="right"] {{ border-right: 1px solid {_PANE_LINE}; }}'
    f"#storeHint {{ {pop_look.NOTE} }}"
    f"#storeName {{ {pop_look.NAME} }}"
    f"#storeTag {{ {pop_look.TAG} }}"
    f"#storeNote {{ color: {theme.ACCENT}; font-size: {pop_look.NOTE_PX}px; font-weight: 700; }}"
    f"#storeWorks {{ color: {theme.TEXT}; font-size: {pop_look.NOTE_PX}px; font-weight: 700; }}"
    f'#storeNote[tone="bad"] {{ color: {theme.BAD}; }}'
    # (user 2026-12-06) a plugin for a platform you're not signed in to: grayed out, its pill signs you in
    f'#storeRow[dim="true"] #storeName, #storeRow[dim="true"] #storeHint, #storeRow[dim="true"] #storeWorks'
    f' {{ color: {theme.MUTED}; }}'
    f'#storeNote[tone="sign"] {{ color: {theme.WARN}; }}'
    f'#storeNote[tone="pictures"] {{ color: {theme.LABEL}; }}'
    + f"#storeRow:hover {{ background: {theme.SELECT_BG}; }}"
    f"#storeBadge {{ color: {theme.SELECT_TEXT}; background: {theme.SELECT_BG}; border: 1px solid {theme.SELECT_EDGE};"
    f" border-radius: 9px; padding: 1px 8px; font-size: 12px; font-weight: 800; }}"
    f"#storeBanner {{ border-radius: 0px; border: none; border-bottom: 1px solid {_PANE_LINE};"
    f" background: transparent; }}"  # (0.8 flat) Featured is one flat strip
    f"#storeTop {{ background: transparent; border: none; border-bottom: 1px solid {_PANE_LINE}; }}"
    f"#storeEyebrow {{ color: {theme.ACCENT}; font-size: 12px; font-weight: 800; letter-spacing: 1px; }}"
    f"#storeBig {{ color: {theme.TEXT_BRIGHT}; font-size: 19px; font-weight: 800; }}"
    f"#storeSection {{ color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; }}"
    f"#storeBody {{ color: {theme.TEXT}; font-size: {pop_look.BODY_PX}px; font-weight: 600; }}"
    f"#storeNeedLabel {{ color: {theme.TEXT_BRIGHT}; font-size: {pop_look.BODY_PX}px; font-weight: 800; }}"
    # (0.8 flat look, user 12-24 "make sure this follows the new design"; Petal set15-b "a Store plugin's page") the
    # plugin's page is one flat pane: a tinted title bar per section with a line under it, flat rows split by lines
    f"#storeFlat {{ background: {_PANE_FILL}; border: 1px solid {_PANE_LINE}; border-radius: 0px; }}"
    f"#storeFlatPart {{ background: transparent; border: none; border-top: 1px solid {_PANE_LINE}; }}"
    f"#storeBar {{ background: {_PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800;"
    f" border: none; border-top: 1px solid {_PANE_LINE}; border-bottom: 1px solid {_PANE_LINE}; padding: 9px 12px; }}"
    f"#storeLine {{ background: {_PANE_LINE}; border: none; }}"
    + card.FIELD_STYLE.replace("QLineEdit", "QLineEdit#storeSearch")
    + theme.button_style(15, "6px 16px", selector="QPushButton#storeBack",
                         extra=f"font-size: {pop_look.BODY_PX}px; font-weight: 800;")
    + theme.button_style(17, "8px 20px", selector="QPushButton#storePill",
                         extra=f"font-size: {pop_look.BODY_PX}px; font-weight: 800; min-height: 20px;")
    + theme.SAVE_COLORS.replace("QPushButton", 'QPushButton#storePill[primary="true"]')
    # (Petal pc-07 store) Update is "use the new one now": Apply's sky blue
    + theme.APPLY_COLORS.replace("QPushButton", 'QPushButton#storePill[apply="true"]')
    + f"#storeAdded {{ color: {theme.ACCENT}; background: transparent; border: 1px solid {theme.SECTION_EDGE};"
    f" border-radius: 13px; padding: 4px 12px; font-size: {pop_look.NOTE_PX}px; font-weight: 800; }}"
    # (Petal set 5) a grid cell's pill is the small one (28 px), its Added chip to match
    + "#storeRow QPushButton#storePill { border-radius: 14px; padding: 0px 16px; font-size: 13px;"
    " min-height: 26px; max-height: 26px; }"
    "#storeRow #storeAdded { padding: 2px 10px; border-radius: 12px; }"
    f"#storeKind {{ color: {theme.LABEL}; font-size: {pop_look.NOTE_PX}px; font-weight: 700; }}"
    # (user 2026-12-02: Remove buttons are red)
    + theme.REMOVE_PILL.replace("border-radius: 15px; padding: 5px 16px;", "").replace("min-height: 20px;", "")
    .replace("QPushButton", 'QPushButton#storePill[remove="true"]')
)


CARD_GAP = 14  # (Petal plugins4) between the Store's cards, as Your Plugins'
CARD_LEAST_W = 268


def card_style() -> str:
    """(Petal plugins4) the Store's plugins as Your Plugins' cards: 12 px corners, a 1 px edge, the pane's shade."""
    return (f"#storeRow, #storeRow[edge=\"right\"] {{ background: {_PANE_FILL}; border: 1px solid {_PANE_LINE};"
            f" border-radius: 12px; }}"
            f"#storeRow:hover {{ background: {theme.mix(_PANE_FILL, theme.RAISED, 0.5)}; }}"
            f"#storeRow #storeAdded {{ color: {theme.MUTED}; border: 1px solid {_PANE_LINE}; }}")


def _restyle(widget: QWidget, name: str, value) -> None:
    """A new value for a property PAGE_STYLE picks by, shown straight away (only when it changes)."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    if widget.testAttribute(Qt.WidgetAttribute.WA_WState_Polished):  # not yet shown: it's styled when it is
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def _pill(text: str, primary: bool = False) -> QPushButton:
    button = QPushButton(tt(text))
    button.setObjectName("storePill")
    button.setProperty("primary", primary)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumWidth(96)
    return button


class StoreRow(QFrame):
    """One plugin in the store: a card in the grid (a click on it, not its pills, opens its page)."""

    def __init__(self, page: PluginStorePage, plugin: plugin_store.StorePlugin, version=None, read: bool = True):
        """version: the installed version already read (read=False), so the card asks the disk nothing."""
        # Made inside the page: with no parent, Windows opened each card as a window of its own for a moment when it
        # was shown before the grid took it (Dew, build 15: 46 flashes and 2.2 s to fill the store)
        super().__init__(page)
        self.hide()  # until the grid lays it out
        self.page, self.plugin = page, plugin
        self.category = category(plugin)
        self.setObjectName("storeRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("See everything about {name}", name=tt(plugin.name)))
        from sprigcast.app import a11y

        a11y.clickable(self, tt(plugin.name), lambda: self.page.show_details(self.plugin))
        col = QVBoxLayout(self)
        col.setContentsMargins(20, 12, 16, 12)
        col.setSpacing(6)
        if page.cards:
            self._card_layout(col, page, plugin, version, read)
            return
        # (Petal pc-07 store) compact: its tile beside its name and shelf, one line about it, one pill
        top = QHBoxLayout()
        top.setSpacing(10)
        self.picture = small_tile(plugin, 36)
        top.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(1)
        self.name = QLabel(tt(plugin.name))  # a name: Title Case (V1 pass)
        self.name.setObjectName("storeName")
        self.name.setWordWrap(True)
        names.addWidget(self.name)
        kind = self.kind = QLabel(shelf_name(self.category))
        kind.setObjectName("storeKind")
        kind.setWordWrap(True)  # (a narrow card: "Chat & Community" on two lines, never a wider grid)
        names.addWidget(kind)
        top.addLayout(names, 1)
        col.addLayout(top)
        self.hint = _hint(tr(plugin.about))
        col.addWidget(self.hint)
        self.works = None  # (what it works with: on its page)
        self.note = QLabel()
        self.note.setObjectName("storeNote")
        self.note.setWordWrap(True)
        self.note.hide()
        col.addWidget(self.note)
        col.addStretch(1)
        pills = QHBoxLayout()
        pills.setSpacing(8)
        self.badge = QLabel("✓  " + tt("Added"))  # added: a quiet chip (Remove is on its page)
        self.badge.setObjectName("storeAdded")
        self.badge.hide()
        pills.addWidget(self.badge)
        self.update_button = _pill(tr("Update"))
        self.update_button.setProperty("apply", True)
        self.update_button.setMinimumWidth(0)
        self.update_button.clicked.connect(lambda: page.update_plugin(plugin))
        self.button = _pill(tr("Add"))
        self.button.setMinimumWidth(0)
        self.button.clicked.connect(self._clicked)
        pills.addWidget(self.button)
        pills.addWidget(self.update_button)
        pills.addStretch(1)
        col.addLayout(pills)
        self.refresh(*(() if read else (version,)))

    def _card_layout(self, col: QVBoxLayout, page, plugin, version, read: bool) -> None:
        """(Petal plugins4) its line icon, name and Add (or a quiet Added tick) on top; "Game · Twitch"; one line
        about it."""
        from sprigcast.app.menu_look import line_mark

        col.setContentsMargins(14, 12, 12, 12)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.picture = QLabel()
        self.picture.setFixedSize(22, 22)
        line_mark(self.picture, tile_of(plugin)[0], 18, theme.TEXT_BRIGHT)
        self.picture.setStyleSheet("background: transparent; border: none;")
        top.addWidget(self.picture)
        self.name = QLabel(tt(plugin.name))
        self.name.setObjectName("storeName")
        self.name.setWordWrap(True)  # (Poppy, es/fr 1024) a long name and a wide Iniciar Sesión: two lines, not cut
        self.name.setMinimumWidth(60)
        top.addWidget(self.name, 1)
        self.badge = QLabel("✓  " + tt("Added"))
        self.badge.setObjectName("storeAdded")
        self.badge.hide()
        top.addWidget(self.badge)
        self.update_button = _pill(tr("Update"))
        self.update_button.setProperty("apply", True)
        self.update_button.setMinimumWidth(0)
        self.update_button.clicked.connect(lambda: page.update_plugin(plugin))
        top.addWidget(self.update_button)
        self.button = _pill(tr("Add"))
        self.button.setMinimumWidth(0)
        self.button.clicked.connect(self._clicked)
        top.addWidget(self.button)
        col.addLayout(top)
        works = short_works(plugin)
        self.kind = QLabel(shelf_name(self.category) + (f" · {works}" if works else ""))
        self.kind.setObjectName("storeKind")
        self.kind.setWordWrap(True)
        col.addWidget(self.kind)
        self.hint = _hint(tr(plugin.about))
        col.addWidget(self.hint)
        self.works = None
        self.note = QLabel()
        self.note.setObjectName("storeNote")
        self.note.setWordWrap(True)
        self.note.hide()
        col.addWidget(self.note)
        col.addStretch(1)
        self.refresh(*(() if read else (version,)))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.page.show_details(self.plugin)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_height()

    def _fit_height(self) -> None:
        """(Dew, build 22) as tall as its words at this width: after Add, the "Added" tag sent the name onto two lines
        and the note showed, and the grid kept the old height, so the name was drawn over the picture."""
        if self.width() > 0:
            self.setMinimumHeight(self.layout().totalHeightForWidth(self.width()))
            # (Dew, 0.7 build 5 PC) after Add, the card grew but its row of the grid didn't move the cards under
            # it at once, so its "Added" chip lay over the card below: the grid is laid out again now
            grid = self.parentWidget().layout() if self.parentWidget() is not None else None
            if grid is not None and self.isVisible():
                grid.invalidate()
                grid.activate()

    def matches(self, words: str, shelf: str) -> bool:
        """Shown for this search and category pick."""
        # (user 12-27 "redundant information", Petal) its group's name only where the tab doesn't already say it
        self.kind.setVisible(shelf in ("all", "added") or self.page.cards)
        if shelf == "added":
            if self.badge.isHidden():
                return False
        elif shelf != "all" and shelf != self.category:
            return False
        if not words:
            return True
        text = " ".join((tt(self.plugin.name), tr(self.plugin.about), tr(self.plugin.works_with),
                         self.plugin.adds)).lower()
        return all(word in text for word in words.lower().split())

    @property
    def installed(self) -> int | None:
        return plugin_store.installed_version(self.page.plugins_dir, self.plugin.id)

    def refresh(self, *known) -> None:
        """known: (the installed version,) when it has just been read elsewhere (off the window's thread)."""
        version = known[0] if known else self.installed
        # Not added yet and its platform isn't signed in: grayed out, and the pill signs you in instead of adding
        self.needs = sign_in_needed(self.plugin) if version is None else ""
        _restyle(self, "dim", bool(self.needs))
        self.button.setText(tt("Sign In") if self.needs else tr("Remove") if version is not None else tr("Add"))
        self.button.setToolTip(tr(self.needs))
        _restyle(self.button, "apply", False)  # (user 01-02 "Yes to all", Petal pick 2) every Sign In is green
        if self.needs and not self.page.cards:  # (Petal: on a card the Sign In button says it already)
            self.note.setText(tr(self.needs))
            _restyle(self.note, "tone", "sign")
            self.note.show()
        elif self.note.property("tone") == "sign":
            self.note.hide()
        self.badge.setVisible(version is not None)
        self.button.setVisible(version is None)  # (Remove: on its page and the plugin's own page)
        _restyle(self.button, "primary", version is None)  # Add stands out; Sign In is the same green
        _restyle(self.button, "remove", version is not None)  # Remove is red
        self.button.setEnabled(self.page.plugins_dir is not None)
        self.update_button.setVisible(version is not None and version < self.plugin.version
                                      and self.plugin.id not in plugin_store.waiting)
        error = self.page.report.failed.get(f"{self.plugin.id}.py") if self.page.report else None
        if error:
            self.note.setText(tr("Couldn't load: {error}", error=error))
            _restyle(self.note, "tone", "bad")
            self.note.show()
        details = getattr(self.page, "details", None)
        if details is not None and details.plugin is not None and details.plugin.id == self.plugin.id:
            details.sync(self)
        self._fit_height()

    def say(self, text: str) -> None:
        self.note.setText(tr(text))
        _restyle(self.note, "tone", "ok")
        self.note.setVisible(bool(text))
        details = self.page.details
        if details is not None and details.plugin is not None and details.plugin.id == self.plugin.id:
            details.sync(self)
        self._fit_height()

    def pictures(self, text: str) -> None:
        """How far its pictures are (app/art_fetch.py), under its card's words; "": they're here."""
        ours = self.note.property("tone") == "pictures"
        if not text and not ours or text and ours and self.note.text() == text:
            return
        if text and not ours:
            self._before = (self.note.text(), self.note.property("tone"), not self.note.isHidden())
        words, tone, shown = (text, "pictures", True) if text else self._before
        self.note.setText(words)
        _restyle(self.note, "tone", tone)
        self.note.setVisible(shown)
        details = self.page.details
        if details is not None and details.plugin is not None and details.plugin.id == self.plugin.id:
            details.sync(self)
        self._fit_height()

    def _clicked(self) -> None:
        if getattr(self, "needs", ""):
            self.page.sign_in.emit()
            return
        if self.installed is None:
            self.page.install(self.plugin)
        else:
            self.page.remove(self.plugin)


class StoreDetails(QFrame):
    """One plugin's page: Back, its picture, name, what it adds, everything about it, what it works with, what's
    new, and the same pills as its card (pressing them presses the card's, so both always agree)."""

    def __init__(self, page: "PluginStorePage"):
        super().__init__()
        self.page, self.plugin = page, None
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(18)
        back = QPushButton(tt("‹ All Plugins"))
        back.setObjectName("storeBack")
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(page.show_browse)
        line = QHBoxLayout()
        line.addWidget(back)
        line.addStretch(1)
        col.addLayout(line)
        # (Petal pc-07 store item) its tile, name and "Shelf · Works With <logos>", the pills on the right; then What
        # It Does and What's New. Only what the plugin itself says (no made-up lists or pictures).
        flat = QFrame()
        flat.setObjectName("storeFlat")
        pane = QVBoxLayout(flat)
        pane.setContentsMargins(0, 0, 0, 0)
        pane.setSpacing(0)
        self.head = QVBoxLayout()
        self.head.setContentsMargins(16, 14, 16, 14)
        pane.addLayout(self.head)
        self.top = QHBoxLayout()
        self.top.setSpacing(20)
        self.head.addLayout(self.top)
        self.pic_slot = QVBoxLayout()
        self.top.addLayout(self.pic_slot)
        text = QVBoxLayout()
        text.setSpacing(6)
        self.name = QLabel()
        self.name.setObjectName("storeBig")
        self.name.setWordWrap(True)
        text.addWidget(self.name)
        tags = QHBoxLayout()
        tags.setSpacing(6)
        self.tag = QLabel()
        self.tag.setObjectName("storeKind")
        tags.addWidget(self.tag)
        self.logos = QHBoxLayout()
        self.logos.setSpacing(4)
        tags.addLayout(self.logos)
        self.badge = QLabel("✓  " + tt("Added"))
        self.badge.setObjectName("storeAdded")
        tags.addSpacing(6)
        tags.addWidget(self.badge)
        tags.addStretch(1)
        text.addLayout(tags)
        self.note = QLabel()
        self.note.setObjectName("storeNote")
        self.note.setWordWrap(True)
        text.addWidget(self.note)
        self.top.addLayout(text, 1)
        pills = QHBoxLayout()
        pills.setSpacing(10)
        self.update_button = _pill(tr("Update"))
        self.update_button.setProperty("apply", True)
        self.update_button.clicked.connect(lambda: self.page.rows[self.plugin.id].update_button.click())
        self.button = _pill(tr("Add"))
        self.button.clicked.connect(lambda: self.page.rows[self.plugin.id].button.click())
        pills.addWidget(self.update_button)
        pills.addWidget(self.button)
        self.top.addLayout(pills)

        box = _flat_part(pane, "What It Does")
        self.about = QLabel()
        self.about.setObjectName("storeBody")
        self.about.setWordWrap(True)
        box.addWidget(self.about)
        self.works = QLabel()
        self.works.setObjectName("storeHint")
        self.works.setWordWrap(True)
        box.addWidget(self.works)
        # (user 2026-12-24 "for each plugin list system requirements in the plugin store"; spot and rows agreed with
        # Petal and Bramble) between What It Does and What's New: a fixed label column (Systems, Sign-In, Needs,
        # Download) and the plain words, split by hairlines. Only what the plugin's header says (plugin_store.
        # requirements), never a guess; no weight until it's measured on a real PC.
        rbox = _flat_part(pane, "System Requirements")
        self.needs = QGridLayout()
        self.needs.setHorizontalSpacing(24)
        self.needs.setVerticalSpacing(10)
        self.needs.setColumnMinimumWidth(0, 120)
        self.needs.setColumnStretch(1, 1)
        rbox.addLayout(self.needs)
        self.new_title = QLabel()
        self.new_title.setObjectName("storeBar")
        pane.addWidget(self.new_title)
        nbox = _flat_part(pane)
        nbox.parentWidget().setObjectName("storeFlatBody")
        self.new = QLabel()
        self.new.setObjectName("storeBody")
        self.new.setWordWrap(True)
        nbox.addWidget(self.new)
        self.version = QLabel()
        self.version.setObjectName("storeHint")
        nbox.addWidget(self.version)
        col.addWidget(flat)
        col.addStretch(1)

    def fill(self, plugin) -> None:
        self.plugin = plugin
        for layout in (self.pic_slot, self.logos):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget() is not None:
                    item.widget().hide()
                    item.widget().deleteLater()
        self.pic_slot.addWidget(small_tile(plugin, 76))
        self.pic_slot.addStretch(1)
        self.name.setText(tt(plugin.name))
        kind = shelf_name(category(plugin))
        if plugin.platforms:
            from sprigcast.app import platform_logos

            self.tag.setText(kind + "  ·  " + tt("Works With"))
            for place in plugin.platforms:
                if platform_logos.has_logo(place):
                    logo = QLabel()
                    logo.setPixmap(platform_logos.tile(place, 20))
                    logo.setToolTip(place.title())
                    logo.setStyleSheet("background: transparent;")
                    self.logos.addWidget(logo)
        else:
            self.tag.setText(kind)
        self.about.setText(tr(plugin.about))
        works = plugin.works_with.strip()
        self.works.setText(tr("Works with: {what}", what=tr(works)) if works else "")
        self.works.setVisible(bool(works))
        self._fill_needs(getattr(plugin, "requirements", ()) or ())
        self.version.setText(tr("Version {n}", n=plugin.version))
        self.new_title.setText(tt("What's New"))
        self.new.setText(plugin_store.whats_new(plugin.new))
        self.new.setVisible(bool(plugin.new))
        row = self.page.rows.get(plugin.id)
        if row is None:  # its card isn't made yet: made now
            self.page._rows_waiting = [p for p in self.page._rows_waiting if p.id != plugin.id]
            self.page._add_row(plugin)
            row = self.page.rows[plugin.id]
        self.sync(row)

    def _fill_needs(self, rows) -> None:
        while self.needs.count():
            item = self.needs.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        at = 0
        for n, (label, words) in enumerate(rows):
            if n:
                rule = QFrame()
                rule.setObjectName("storeLine")
                rule.setFixedHeight(1)
                self.needs.addWidget(rule, at, 0, 1, 2)
                at += 1
            name = QLabel(tt(label))
            name.setObjectName("storeNeedLabel")
            name.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            self.needs.addWidget(name, at, 0, Qt.AlignmentFlag.AlignTop)
            value = QLabel("\n".join(tr(w) for w in str(words).split("\n")))  # a long Needs list grows, never cut
            value.setObjectName("storeBody")
            value.setWordWrap(True)
            self.needs.addWidget(value, at, 1)
            at += 1

    def sync(self, row: StoreRow) -> None:
        """The card's state, here too: its pill's words and colour, Update, the Added badge and its note."""
        self.button.setText(row.button.text())
        self.button.setEnabled(row.button.isEnabled())
        self.button.setToolTip(row.button.toolTip())
        for name in ("primary", "remove"):
            _restyle(self.button, name, row.button.property(name))
        self.update_button.setVisible(not row.update_button.isHidden())
        self.badge.setVisible(not row.badge.isHidden())
        self.note.setText(row.note.text())
        _restyle(self.note, "tone", row.note.property("tone"))
        self.note.setVisible(not row.note.isHidden())


PLATFORM_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}


def short_works(plugin) -> str:
    """(Petal) a card's "Works With": just the platforms ("Twitch, YouTube, Kick, TikTok"), or its own words when
    they're short ("Any Sprig"); the long version is on the plugin's page."""
    names = [PLATFORM_NAMES.get(p, p.title()) for p in (getattr(plugin, "platforms", ()) or ())]
    works = tr(plugin.works_with) if plugin.works_with else ""
    if names:
        if "TikTok" in (plugin.works_with or "") and "TikTok" not in names:
            names.append("TikTok")
        return ", ".join(names)
    return works if len(works) <= 30 else ""


def sign_in_needed(plugin) -> str:
    """"Sign in to Twitch" when a store plugin needs a platform you're not signed in to, else "" (main's
    plugin_store.needs_sign_in; "" on a build from before it). Read as the store opens, QSettings only."""
    needs = getattr(plugin_store, "needs_sign_in", None)
    if needs is None or not getattr(plugin, "sign_in", True):
        return ""
    try:
        return needs(tuple(getattr(plugin, "platforms", ()) or ()))
    except Exception:  # noqa: BLE001 - a plugin that can't say is never blocked
        return ""


class PluginStorePage(QWidget):
    changed = Signal()  # a plugin was added or removed: menus that list plugin sources should refresh
    sign_in = Signal()  # a grayed-out plugin's Sign In: the window closes and Settings → Stream opens

    def __init__(self, plugins_dir: Path | None, report: PluginReport | None, open_plugins_folder=None,
                 collection=None, parent: QWidget | None = None, on_air: bool = False, known=None, cards: bool = False):
        """known: (the store's plugins, {plugin id: installed version}) read off the window's thread (read_store);
        None: read here. cards: (Petal pc-08 plugins4, the Plugins window) each plugin a card on the well, Add or a
        quiet tick at its top right, the kinds as one drop-down the window puts in its bar."""
        super().__init__(parent)
        self.cards = cards
        self.plugins_dir = plugins_dir
        self.on_air = on_air  # live or recording when Settings opened
        self.collection = collection  # to warn before removing a plugin something still uses
        self.report = report if report is not None else PluginReport()
        self.rows: dict[str, StoreRow] = {}
        from sprigcast import art_packs
        from sprigcast.app import art_fetch

        self._games = sorted({p for _folders, plugins in art_packs.PACKS.values() for p in plugins})
        if art_fetch.running() is not None:
            art_fetch.running().changed.connect(self._pictures_moved)
        self.setStyleSheet(PAGE_STYLE + (card_style() if cards else ""))

        # The top: a search and the category picks (gray pick, as every pick-one switch)
        from sprigcast.app import icons
        from sprigcast.app.segmented import Segmented

        self.top_bar = QFrame(self)  # (0.8 flat) the search and picks over a hairline
        self.top_bar.setObjectName("storeTop")
        top = self._top_box = QHBoxLayout(self.top_bar)
        top.setContentsMargins(20, 10, 20, 10)
        top.setSpacing(12)
        self.search = QLineEdit()
        self.search.setObjectName("storeSearch")
        self.search.setPlaceholderText(tt("Search Plugins"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme.LABEL, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.setMinimumWidth(200)
        self.search.textChanged.connect(lambda _t: self._apply_filter())
        top.addWidget(self.search, 1)
        self.shelf = "all"
        self.shelves = Segmented([(v, t) for v, t in CATEGORIES], "all")
        self.shelves.setStyleSheet(self.shelves.styleSheet() + theme.pick_checked("QFrame#segmented QPushButton"))
        self.shelves.setAccessibleName(tr("Category"))
        self.shelves.picked.connect(self._pick_shelf)
        top.addWidget(self.shelves)

        plugins, versions = known if known is not None else (plugin_store.catalog(), None)
        self._versions = versions
        self._ids = [p.id for p in plugins]  # every store plugin, cards made or not yet

        # The banner: an update waiting, else today's featured plugin
        self.banner = None
        pick, eyebrow = featured(plugins, versions if versions is not None
                                 else {p.id: plugin_store.installed_version(plugins_dir, p.id) for p in plugins})
        if pick is not None:
            self.banner = self._banner(pick, eyebrow)

        # The shelf: cards in 3 or 4 columns, as the window's width allows
        # (0.8 flat, Petal set 5) "45 Plugins" as a tinted bar, the cards a flat grid split by lines
        store = QFrame(self)
        store.setObjectName("storeShelf")
        store.setStyleSheet("#storeShelf { background: transparent; border: none; }")
        sbox = QVBoxLayout(store)
        sbox.setContentsMargins(0, 0, 0, 12)
        sbox.setSpacing(0)
        shelf_bar = QFrame()
        shelf_bar.setObjectName("storeShelfBar")
        shelf_bar.setFixedHeight(40)
        shelf_bar.setStyleSheet(f"#storeShelfBar {{ background: {_PANE_TITLE}; border: none;"
                                f" border-bottom: 1px solid {_PANE_LINE}; }}")
        head = QHBoxLayout(shelf_bar)
        head.setContentsMargins(20, 0, 20, 0)
        self.count = QLabel()
        self.count.setObjectName("storeSection")
        head.addWidget(self.count)
        head.addStretch(1)  # (user 12-27: no "Nothing here runs until you add it": the Add button says it)
        sbox.addWidget(shelf_bar)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(0)
        self.grid.setVerticalSpacing(0)
        self.columns = 3
        sbox.addLayout(self.grid)
        self.empty = _hint(tr("No plugins match. Try another word or category."))
        self.empty.setContentsMargins(20, 12, 20, 0)
        self.empty.hide()
        sbox.addWidget(self.empty)
        self._sbox = sbox
        # Read off the window's thread (known): the first few cards now, the rest a few a tick (all at once they
        # were 90 ms of the open on the PC while live, 2026-11-18). Read here (tests, older callers): all now.
        now = plugins if known is None else plugins[:self.ROWS_FIRST]
        self._rows_waiting = list(plugins[len(now):])
        self.details = None
        for plugin in now:
            self._add_row(plugin, lay=False)
        self._apply_filter()
        if not plugins:
            sbox.addWidget(_hint(tr("Nothing in the store yet.")))
        hold_row, self.hold = pop_look.switch_row("Hold updates while live or recording", hold_on_air())
        self.hold.toggled.connect(lambda on: QSettings().setValue(HOLD_ON_AIR, on))
        sbox.addSpacing(8)
        self._hold_row = hold_row
        hold_row.setContentsMargins(20, 0, 20, 0)
        sbox.addLayout(hold_row)
        self._count()
        if self._rows_waiting:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(self.ROW_GAP_MS, self, self._more_rows)

        mine, mbox = _card(tr("Your Plugins"))
        self.mine = QLabel()
        self.mine.setStyleSheet(pop_look.NAME)
        self.mine.setWordWrap(True)
        self.mine.setTextFormat(Qt.TextFormat.RichText)
        mbox.addWidget(self.mine)
        mbox.addWidget(_hint(tr("Made your own? Put its .py file in the plugins folder and restart SprigCast. "
                             "Plugins can do anything SprigCast can, so only add ones you trust.")))
        if open_plugins_folder is not None:
            folder = _pill(tr("Open plugins folder"))
            folder.clicked.connect(open_plugins_folder)
            line = QHBoxLayout()
            line.addWidget(folder)
            line.addStretch(1)
            mbox.addLayout(line)

        # Browsing (search, banner, shelf, your own) or one plugin's page
        self.browse = QWidget()
        layout = QVBoxLayout(self.browse)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.top_bar)
        if self.banner is not None:
            layout.addWidget(self.banner)
        layout.addWidget(store)
        if cards:
            self._as_cards(store, shelf_bar)
        mine.setContentsMargins(20, 12, 20, 0)
        layout.addWidget(mine)
        layout.addStretch(1)
        self.details = StoreDetails(self)
        self.details.hide()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.browse)
        outer.addWidget(self.details)
        self._refresh_mine()

    # cards made with the page itself (it's put in its scroll in the same go). (Dew filmed build 6, 2026-12-28: with
    # one, a lone card sat top left and the page re-laid itself in 28 steps over 2 s, the user's "blink".) A first
    # screen of them now, so the rest arrive below what's in view.
    ROWS_FIRST = 9
    ROWS_PER_STEP = 2  # then this many a tick: 4 a tick were 147 ms over the fill on the PC while live (2026-11-18)
    ROW_GAP_MS = 15
    CARD_NARROW = 230  # 3 columns only while each card keeps this much, else 2
    CARD_LEAST = 260  # 4 columns only while each card keeps this much (Petal 12-23: names and shelves on one line)
    EDGES = 100  # the shelf card's own padding, the scroll bar and the page's margins, around the grid

    def _banner(self, plugin, eyebrow: str) -> QFrame:
        banner = QFrame(self)  # (with a parent from the start: never a window of its own, see StoreRow)
        banner.setObjectName("storeBanner")
        row = QHBoxLayout(banner)
        row.setContentsMargins(20, 12, 20, 12)
        row.setSpacing(18)
        pic = picture(plugin, 80, 52)
        pic.setFixedWidth(128)
        row.addWidget(pic)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addStretch(1)
        top = QLabel(tt(eyebrow).upper())
        top.setObjectName("storeEyebrow")
        text.addWidget(top)
        name = QLabel(tt(plugin.name))
        name.setObjectName("storeBig")
        text.addWidget(name)
        about = QLabel(plugin_store.whats_new(plugin.new) if eyebrow == "Update Ready" and plugin.new else tr(plugin.about))
        about.setObjectName("storeBody")
        about.setWordWrap(True)
        text.addWidget(about)
        more = _pill(tr("See More"), primary=True)  # (Petal set 5) at the strip's right
        more.setMinimumWidth(0)
        more.clicked.connect(lambda: self.show_details(plugin))
        text.addStretch(1)
        row.addLayout(text, 1)
        row.addWidget(more, 0, Qt.AlignmentFlag.AlignVCenter)
        banner.plugin = plugin
        return banner

    def _as_cards(self, store: QFrame, shelf_bar: QFrame) -> None:
        """(Petal plugins4) the cards on the well, 14 px apart; no featured strip or count bar; the kinds a drop-down
        (self.kinds) for the window's bar, the search the window's too."""
        from PySide6.QtWidgets import QComboBox

        self.top_bar.hide()
        shelf_bar.hide()
        if self.banner is not None:
            self.banner.hide()
            self.banner = None
        store.setStyleSheet(f"#storeShelf {{ background: {theme.BG}; border: none; }}")
        self.grid.setHorizontalSpacing(CARD_GAP)
        self.grid.setVerticalSpacing(CARD_GAP)
        self.grid.setContentsMargins(CARD_GAP + 4, CARD_GAP + 4, CARD_GAP + 4, 4)
        self._hold_row.setContentsMargins(CARD_GAP + 6, 4, CARD_GAP + 6, 0)
        self.kinds = QComboBox()
        self.kinds.setObjectName("storeKinds")
        self.kinds.setAccessibleName(tr("Category"))
        for value, words in CATEGORIES:
            self.kinds.addItem(tt("All Kinds") if value == "all" else tt(words).replace("&&", "&"), value)
        self.kinds.currentIndexChanged.connect(lambda _i: self._pick_shelf(self.kinds.currentData()))

    def _pick_shelf(self, shelf) -> None:
        self.shelf = shelf
        self._apply_filter()

    def _apply_filter(self) -> None:
        """Lay the cards that match the search and category in the grid, in the store's order."""
        words = self.search.text().strip()
        shown = [self.rows[i] for i in self._ids if i in self.rows and self.rows[i].matches(words, self.shelf)]
        laid = getattr(self, "_laid", None)
        if laid is not None and laid == (self.columns, shown[:len(laid[1])]):
            start = len(laid[1])  # the same cards with more after them (cards still coming): only the new ones
        else:
            start = 0  # every card laid out again; each re-laid card cost a grid move, n²/2 over the fill
            while self.grid.count():
                self.grid.takeAt(0)
        # Into the grid first, then shown: a card is in its place inside the page before it's drawn
        for n, row in enumerate(shown[start:], start):
            self.grid.addWidget(row, n // self.columns, n % self.columns)
        for n, row in enumerate(shown):  # (0.8 flat) a line between columns, none at the pane's edge
            _restyle(row, "edge", "right" if n % self.columns < self.columns - 1 else "none")
        keep = set(map(id, shown))
        for row in self.rows.values():
            if (id(row) in keep) != row.isVisibleTo(self):
                row.setVisible(id(row) in keep)
        self._laid = (self.columns, list(shown))
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < self.columns else 0)
            self.grid.setColumnMinimumWidth(c, 0)
        if self.banner is not None:
            self.banner.setVisible(not words and self.shelf == "all")
        hold = getattr(self, "_hold_row", None)
        if hold is not None:  # (Dew, build 6) a setting, not a result: it shows with the whole store, not a search
            browsing = not words and self.shelf == "all"
            for i in range(hold.count()):
                widget = hold.itemAt(i).widget()
                if widget is not None and widget.isVisibleTo(self) != browsing:
                    widget.setVisible(browsing)
        self.empty.setVisible(not shown and not self._rows_waiting)
        self._count(len(shown))

    def _count(self, shown: int | None = None) -> None:
        total = len(self._ids)
        shown = total if shown is None else shown
        self.count.setText(tr("{n} Plugins", n=total) if shown == total and not self.search.text().strip()
                           and self.shelf == "all" else tr("{n} of {total} Plugins", n=shown, total=total))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        chat = self.shelves.buttons.get("community")
        if chat is not None:  # (Petal set 5) a narrow window: the pick says "Chat"
            narrow = self.window().width() < NARROW_WINDOW
            words = tt("Chat") if narrow else tt("Chat && Community")
            if chat.text() != words:
                chat.setText(words)
                self._even_picks(narrow)
        # (Poppy, 1024 check) where the search and the picks don't fit on one line, the picks go under the search;
        # the room is the scroll's view, not the page (a page is never narrower than its own first line)
        from PySide6.QtWidgets import QBoxLayout, QScrollArea

        view, scroll = self.width(), self.parentWidget()
        while scroll is not None and not isinstance(scroll, QScrollArea):
            scroll = scroll.parentWidget()
        if scroll is not None:
            view = scroll.viewport().width()
        need = self.search.minimumWidth() + self.shelves.sizeHint().width() + 12 + 40
        direction = QBoxLayout.Direction.TopToBottom if view < need else QBoxLayout.Direction.LeftToRight
        if self._top_box.direction() != direction:
            self._top_box.setDirection(direction)
        room = min(self.width(), view) - self.EDGES - 3 * self.grid.horizontalSpacing()
        # (Poppy, 1024 check: a narrow window ran the third column off the pane) 2 columns where 3 don't fit
        columns = 4 if room >= 4 * self.CARD_LEAST else 3 if room >= 3 * self.CARD_NARROW else 2
        if self.cards:  # (Petal plugins4) as Your Plugins: three across at most, fewer when narrow
            room = min(self.width(), view) - 2 * (CARD_GAP + 4) + CARD_GAP
            # (Poppy, es/fr 1024) as wide as the widest card needs: Iniciar Sesión / Se Connecter are wider
            least = max([CARD_LEAST_W] + [r.minimumSizeHint().width() for r in self.rows.values()])
            columns = max(1, min(3, room // (least + CARD_GAP)))
        if columns != self.columns:
            self.columns = columns
            self._apply_filter()

    def _even_picks(self, even: bool) -> None:
        """(Petal 420) narrow: every pick as wide as the widest, its words centred, so the gaps are even; wide: each
        as wide as its words (six even ones there would be far too wide)."""
        from sprigcast.app.segmented import room_for_bold

        buttons = list(self.shelves.buttons.values())
        for button in buttons:
            room_for_bold(button)
        if even:
            widest = max(b.minimumWidth() for b in buttons)
            for button in buttons:
                button.setMinimumWidth(widest)
        self.shelves.adjustSize()

    def show_details(self, plugin) -> None:
        """One plugin's page, over the shelf (Back returns to it where it was)."""
        self.details.fill(plugin)
        self.browse.hide()
        self.details.show()
        self._scroll_to_top()

    def show_browse(self) -> None:
        self.details.hide()
        self.browse.show()

    def _scroll_to_top(self) -> None:
        from PySide6.QtWidgets import QScrollArea

        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            parent.verticalScrollBar().setValue(0)

    def _add_row(self, plugin, lay: bool = True) -> None:
        versions = self._versions
        row = (StoreRow(self, plugin) if versions is None
               else StoreRow(self, plugin, versions.get(plugin.id), read=False))
        self.rows[plugin.id] = row
        if lay:  # (a batch lays the grid once: once per card re-laid every card, 359 ms on the PC, build 9)
            self._apply_filter()

    def _more_rows(self) -> None:
        theme.ui_burst()  # Python's lock handed back quickly while they're made (the open's own burst has ended)
        for plugin in self._rows_waiting[:self.ROWS_PER_STEP]:
            self._add_row(plugin, lay=False)
        del self._rows_waiting[:self.ROWS_PER_STEP]
        self._apply_filter()
        self._pictures_moved()
        if self._rows_waiting:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(self.ROW_GAP_MS, self, self._more_rows)

    def finish(self) -> None:
        """Make every card still waiting."""
        while self._rows_waiting:
            self._add_row(self._rows_waiting.pop(0), lay=False)
        self._apply_filter()

    def _store_files(self) -> set[str]:
        return {f"{pid}.py" for pid in self._ids}

    def _refresh_mine(self) -> None:
        store = self._store_files()
        lines = [f"<span style='color:{theme.ACCENT}'>✓</span>&nbsp; {name}"
                 for name in self.report.loaded if name not in store]
        lines += [f"<span style='color:{theme.BAD}'>✗</span>&nbsp; {name}: {error}"
                  for name, error in self.report.failed.items() if name not in store]
        self.mine.setText(("<br>".join(lines) if lines else tr("<span style='color:{LABEL}'>None yet.</span>", LABEL=theme.LABEL)))

    def used_by(self, plugin_id: str) -> list[str]:
        """Names of sources made with this plugin."""
        if self.collection is None:
            return []
        from sprigcast.core.source import known_kinds, source_class

        module = f"sprigcast_plugin_{plugin_id}"
        kinds = {k for k in known_kinds() if getattr(source_class(k), "__module__", "") == module}
        return [s.name for s in self.collection.sources if s.kind in kinds]

    def _pictures_moved(self) -> None:
        """The games' big pictures: each added game's card says how far they are."""
        from sprigcast.app import art_fetch

        fetcher = art_fetch.running()
        if fetcher is not None:
            for plugin_id in self._games:
                row = self.rows.get(plugin_id)
                if row is not None:
                    row.pictures(fetcher.status(plugin_id) if not row.badge.isHidden() else "")

    def install(self, plugin: plugin_store.StorePlugin) -> None:
        if self.plugins_dir is None:
            return
        try:
            error = plugin_store.install(self.plugins_dir, plugin, self.report)
        except OSError as exc:
            error = str(exc)
        row = self.rows[plugin.id]
        row.refresh()
        if error is None:
            row.say("Added. Find it beside Sprigs: + › Plugins." if plugin.adds == "Source"
                    else "Added.")
            self._pictures_moved()
        self.changed.emit()

    def update_plugin(self, plugin: plugin_store.StorePlugin) -> None:
        """Update now, or once the stream and recording stop (Hold plugin updates while live or recording)."""
        if self.on_air and hold_on_air():
            plugin_store.waiting[plugin.id] = plugin
            row = self.rows[plugin.id]
            row.refresh()
            row.say("Updates once you stop.")
            return
        self.install(plugin)
        if plugin.new:
            self.rows[plugin.id].say(tr("Updated. {what}", what=plugin_store.whats_new(plugin.new)))

    def remove(self, plugin: plugin_store.StorePlugin) -> None:
        if self.plugins_dir is None:
            return
        used = self.used_by(plugin.id)
        if used:
            from PySide6.QtWidgets import QMessageBox

            # (Dew, 0.7 build 5 PC: "Acorn Toss use Acorn Toss.") its leaves usually carry its own name: said as
            # how many leaves, and one leaf is "uses"
            others = [n for n in used if n != tt(plugin.name) and n != plugin.name]
            if len(used) == 1:
                ask = (tr("Your {name} sprig will show nothing once the plugin is gone. Remove it?", name=tt(plugin.name))
                       if not others else
                       tr("{leaf} uses {name}. It will show nothing once the plugin is gone. Remove it?",
                          leaf=used[0], name=tt(plugin.name)))
            else:
                ask = tr("{count} sprigs use {name}. They will show nothing once the plugin is gone. Remove it?",
                         count=len(used), name=tt(plugin.name))
            answer = msgbox.question(self, tr("Remove Plugin"), ask, go=tt("Remove"))
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            plugin_store.remove(self.plugins_dir, plugin.id, self.report)
        except OSError as exc:
            self.rows[plugin.id].say(f"Couldn't remove it: {exc}")
            return
        row = self.rows[plugin.id]
        row.refresh()
        row.say("Removed. It's gone for good the next time SprigCast starts.")
        self.changed.emit()


class PluginStoreWindow(CardWindow):
    """Tools → Plugin store: the store in a window of its own (it used to be a Settings page).

    fill_after_show: the window shows at once and the store is made just after its first paint (made first, it
    held the window 94 ms on the PC while live, 2026-11-18). `changed` passes on the store's own."""

    changed = Signal()

    def __init__(self, plugins_dir: Path | None, report: PluginReport | None, open_plugins_folder=None,
                 collection=None, on_air: bool = False, parent: QWidget | None = None,
                 fill_after_show: bool = False):
        from sprigcast.app.settings_window import window_style

        super().__init__("Plugin store", parent, (1040, 760), name="settingsWindow")
        from sprigcast.app.card import screen_room

        room = screen_room(self)
        if room is not None:  # 4 columns where the screen has room, 3 on a small one
            self.resize(min(self.width(), room.width() - 24), min(self.height(), room.height() - 24))
        self.setStyleSheet(window_style())
        self._args = (plugins_dir, report, open_plugins_folder, collection, on_air)
        self.wants_sign_in = False  # a grayed-out plugin's Sign In was pressed: Settings → Stream opens after
        root = QVBoxLayout(self.card)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(16)
        root.addWidget(pop_look.title("Plugin Store"))
        self._slot = QVBoxLayout()
        root.addLayout(self._slot, 1)
        self._waiting = fill_after_show
        if not fill_after_show:
            self._fill()
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton(tt("Close"))
        close.setStyleSheet(pop_look.CLOSE_PILL)
        close.setMinimumWidth(96)
        close.setAutoDefault(False)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        root.addLayout(row)

    def _fill(self, known=None) -> None:
        if "store" in self.__dict__:
            return
        from sprigcast.app.output_page import _scrolled

        plugins_dir, report, open_plugins_folder, collection, on_air = self._args
        self._waiting = False
        self.store = PluginStorePage(plugins_dir, report, open_plugins_folder, collection, on_air=on_air,
                                     known=known)
        self.store.changed.connect(self.changed)
        self.store.sign_in.connect(self._sign_in)
        self._slot.addWidget(_scrolled(self.store), 1)

    def _sign_in(self) -> None:
        self.wants_sign_in = True
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._waiting:
            self._waiting = False
            # The store's list and what's installed are read on a worker (a file read per plugin on the window's
            # thread was 113-167 ms of the open on the PC while live, 2026-11-18); the cards are made once it's back.
            from sprigcast.core import workers

            read = _StoreRead()  # no parent: the worker may finish after this window closed
            read.done.connect(self._read_back, Qt.ConnectionType.QueuedConnection)
            plugins_dir = self._args[0]
            workers.run(lambda: read.done.emit(read_store(plugins_dir)), name="plugin store")

    def _read_back(self, known) -> None:
        import shiboken6

        if shiboken6.isValid(self):
            theme.ui_burst()  # (read back a moment after the open: its own burst has ended)
            self._fill(known)


class _StoreRead(QObject):
    done = Signal(object)


def read_store(plugins_dir: Path | None) -> tuple[list, dict] | None:
    """The store's plugins and the installed version of each (None: not added). Reads files: not on the UI thread."""
    try:
        plugins = plugin_store.catalog()
        return plugins, {p.id: plugin_store.installed_version(plugins_dir, p.id) for p in plugins}
    except Exception:  # noqa: BLE001 (the window then reads them itself, as it used to)
        log.exception("plugin store: couldn't read the store")
        return None
