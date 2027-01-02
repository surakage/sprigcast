"""Stream settings page: one entry per place you go live (Twitch, YouTube, TikTok, ...)."""

from __future__ import annotations

import html
import logging
import sys
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.core import systems
from sprigcast.app import message as msgbox
from sprigcast.app.modal import modal
from sprigcast.app import platform_logos, theme
from sprigcast.app.live_stage import Switch
from sprigcast.app.wrap_row import WrapRow
from sprigcast.core.scene import Output, SceneCollection
from sprigcast.output import service_signin, twitch_auth
from sprigcast.output.keys import get_key, set_key
from sprigcast.output.stream import SERVICES, SHOW_ALL, TOP_SERVICES, preset_size, sizes_for
from sprigcast.core.lang import tr, tt


def output_label(output: Output) -> str:
    return _output_label(output) + ("" if output.enabled else "  (off)")


def _output_label(output: Output) -> str:
    service = SERVICES.get(output.service or "custom", SERVICES["custom"])
    label = f"{service.label}  ·  {output.canvas}"
    if output.enhanced and output.service == "twitch":
        from sprigcast.output.enhanced import sends_vertical

        return label + ("  ·  Enhanced + vertical" if sends_vertical(output) else "  ·  Enhanced")
    if output.size:
        label += f" {output.size[0]}×{output.size[1]}"
    if output.fps:
        label += f" {output.fps} fps"
    if output.bandwidth_test and service.bandwidth_test:
        label += "  (test)"
    return label


CARD_TILE = 28  # a place card's logo tile
PLACE_CARDS_STYLE = (
    f"#placeCards {{ background: transparent; border: none; outline: none; padding: 0px; }}"
    f"#placeCards::item {{ background: {theme.SECTION}; color: {theme.TEXT}; border: 1px solid {theme.SECTION_EDGE};"
    f" border-radius: 14px; padding: 10px 14px; margin-bottom: 8px; }}"
    f"#placeCards::item:hover {{ background: {theme.RAISED_HOVER}; }}"
    f"#placeCards::item:selected {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT};"
    f" border-color: {theme.LABEL}; }}"  # (picks are gray, never green: user 2026-12-03, again 2026-12-10)
    f"QPushButton#streamAdd {{ background: transparent; color: {theme.LABEL}; border: 1px dashed {theme.FIELD_EDGE};"
    f" border-radius: 14px; padding: 10px 14px; font-weight: 600; }}"
    f"QPushButton#streamAdd:hover {{ color: {theme.TEXT_BRIGHT}; border-color: {theme.LABEL}; }}"
    f"#streamListTitle {{ color: {theme.MUTED}; font-size: 12px; font-weight: 600; letter-spacing: 1px; }}"
)


def _heading(text: str, size: int) -> QLabel:
    label = QLabel(tr(text))
    font = label.font()
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold)
    label.setFont(font)
    return label



# A place's account (user 2026-12-02): connected is a green chip with the name, not connected the Sign In button
# (green since user 01-02, Petal pick 2).
CONNECTED_CHIP = ("QLabel { background: " + theme.pearl_fill("#5fdd97") + ";"  # (user 2026-12-04: no glow)
                  " color: #0c2b1a; border: 1px solid #2a9a5c; border-radius: 15px; padding: 5px 14px; }")
# (Dew, build 18) connected once, but Twitch turned down renewing it: an amber chip and Reconnect, never a green tick
EXPIRED_CHIP = ("QLabel { background: " + theme.pearl_fill(theme.WARN) + ";"
                " color: #2b2209; border: 1px solid #a8892c; border-radius: 15px; padding: 5px 14px; }")

ACCOUNT_LETTERS = 26  # a longer account name is shortened in its chip (the tooltip has it whole)


def _short_name(name: str) -> str:
    """The account chip's words: the name, cut with "…" when it's long, so the account line never pushes the card
    wider than the screen."""
    return name if len(name) <= ACCOUNT_LETTERS else name[:ACCOUNT_LETTERS - 1].rstrip() + "…"


class Segment(QFrame):
    """A row of choices in one dark rounded strip (V1): Horizontal | Vertical, or Qualities 1 to 5.

    fill=True lights every choice up to the picked one ("up to 3"); dim() fades them while something else decides
    (Let Twitch choose)."""

    def __init__(self, choices, on_pick, fill: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("streamSeg")
        self.fill, self.on_pick, self.value, self._dim = fill, on_pick, None, False
        from PySide6.QtWidgets import QSizePolicy

        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # as wide as its choices
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.buttons: dict = {}
        for value, text in choices:
            button = QPushButton(text)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(text)
            button.clicked.connect(lambda _=False, v=value: self._clicked(v))
            if fill:
                button.setFixedWidth(34)
            else:
                from sprigcast.app.segmented import room_for_bold

                room_for_bold(button)  # (the picked one is bolder: its words never lose their edges)
            row.addWidget(button)
            self.buttons[value] = button
        self._restyle()

    def _clicked(self, value) -> None:
        self.pick(value)
        self.on_pick(value)

    def pick(self, value) -> None:
        self.value = value
        keys = list(self.buttons)
        upto = keys.index(value) if value in keys else -1
        for i, (key, button) in enumerate(self.buttons.items()):
            button.setChecked(i <= upto if self.fill else key == value)
        self._restyle()

    def dim(self, on: bool) -> None:
        if on != self._dim:
            self._dim = on
            self._restyle()

    def _restyle(self) -> None:
        """The brand's quick picks (segmented.py): the same field, words and silver pick as every other one in
        Settings (user 2026-12-10: Stream's Canvas pick didn't follow the brand style)."""
        t = theme
        style = (
            f"#streamSeg {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE}; border-radius: 12px; }}"
            f"#streamSeg QPushButton {{ background: transparent; color: {t.TEXT_BRIGHT}; border: none;"
            f" border-radius: 9px; padding: 5px 14px; min-height: 18px; font-weight: 500; }}"
            f"#streamSeg QPushButton:hover {{ color: {t.TEXT_BRIGHT}; background: {t.RAISED}; }}"
            + t.pick_checked("#streamSeg QPushButton")
            + f"#streamSeg QPushButton:disabled {{ color: {t.LABEL}; }}"
        )
        if self._dim:  # Let Twitch choose: the picks fade while Twitch decides
            style += (f"#streamSeg QPushButton {{ color: {t.MUTED}; }}"
                      f"#streamSeg QPushButton:checked {{ background: {t.RAISED}; color: {t.MUTED}; }}")
        if style == self.styleSheet():  # (Dew, build 17 live: 1,148 ms here while the Stream window loaded) a
            return  # pick changes :checked, which the sheet follows by itself; the same sheet set again polished
        began = time.perf_counter()  # every button once more
        self.setStyleSheet(style)
        took = 1000 * (time.perf_counter() - began)
        if took >= 50:
            log.info("stream: a quick pick's look took %.0f ms to set (%d choices)", took, len(self.buttons))

LABEL_W = 104  # every card's labels share one column, so the fields line up down the page
LABEL_W_MAX = 104  # longer labels wrap: a wider column pushed a French page past a 1024x768 window


def _section(title: str) -> tuple[QWidget, QFormLayout]:
    """A titled section card, like every Settings section: a leaf before the title."""
    card = QFrame()
    card.setObjectName("streamCard")  # styled by the page (PAGE_STYLE)
    outer = QVBoxLayout(card)
    outer.setContentsMargins(0, 0, 0, 22)
    outer.setSpacing(18)
    head = QHBoxLayout()
    head.setContentsMargins(24, 16, 24, 0)
    head.setSpacing(10)
    leaf = QLabel()
    leaf.setObjectName("streamLeaf")
    leaf.setFixedSize(14, 14)
    head.addWidget(leaf)
    head.addWidget(_heading(tr(title), theme.SECTION_TITLE_PX), 1)
    outer.addLayout(head)
    form = QFormLayout()
    form.setContentsMargins(26, 0, 26, 0)
    form.setHorizontalSpacing(14)
    form.setVerticalSpacing(12)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    outer.addLayout(form)
    _FORMS.append(form)
    return card, form


_FORMS: list[QFormLayout] = []


def _line_up_labels(forms: list[QFormLayout]) -> None:
    labels = []
    for form in forms:
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            if item is not None and item.widget() is not None:
                label = item.widget()
                label.setObjectName("streamLabel")  # styled by the page (PAGE_STYLE)
                if isinstance(label, QLabel):
                    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                label.ensurePolished()
                labels.append(label)
    # One column for every card, a little wider for longer words (other languages); a label longer still goes
    # onto two lines rather than cut off or pushing the page past a small window (1024x768).
    width = min(LABEL_W_MAX, max([LABEL_W] + [label.sizeHint().width() for label in labels]))
    for label in labels:
        if isinstance(label, QLabel) and label.sizeHint().width() > width:
            label.setWordWrap(True)
        label.setFixedWidth(width)


# The page's look in one style sheet, picked by object names: a style sheet on each card, label and note was
# 30-odd of them, and the page was 245 ms of Settings' warm-up slices on the PC (2026-11-18, just after start).
def _leaf_rule() -> str:
    try:
        pic = theme.nature_pictures()
    except OSError:  # can't write the picture: titles without the leaf
        return ""
    return f"#streamLeaf {{ image: url({pic['section_leaf']}); background: transparent; }}"


PAGE_STYLE = (
    f"#streamCard {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 20px; }}"
    f"#streamCard QLabel {{ color: {theme.LABEL}; }}"
    f"#streamLabel {{ color: {theme.LABEL}; }}"
    f"#streamCard QLabel#streamStrong {{ color: {theme.TEXT}; font-weight: 600; }}"
    f"#streamMuted {{ color: {theme.MUTED}; }}"
    "#streamScroll, #streamForm { background: transparent; }"
    f"#streamWarn {{ color: {theme.WARN}; }}"
    f"#streamDivider {{ background: {theme.EDGE}; }}"
    + PLACE_CARDS_STYLE
    + theme.button_style(13, "6px 13px", "QPushButton#streamSmall, QPushButton#streamRemove")
    + theme.REMOVE_PILL.replace("QPushButton", "QPushButton#streamRemove")  # (user 2026-12-02: Remove is red)
    + f"#streamCard QLineEdit, #streamCard QComboBox, #streamCard QSpinBox {{ background: {theme.FIELD};"
    f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; padding: 6px 13px; min-height: 20px; }}"
    + f"#streamCard QLineEdit:focus, #streamCard QComboBox:focus, #streamCard QSpinBox:focus"
    f" {{ border-color: {theme.ACCENT}; }}"
    + "#streamCard QComboBox::drop-down { border: none; width: 34px; background: transparent; }"
    # No arrow buttons on number boxes (type, scroll or use the arrow keys), as in the V1 mockup: the drawn
    # ones sat chopped off against the rounded edge (user 2026-12-02, "glitched and misshaped").
    + "#streamCard QSpinBox::up-button, #streamCard QSpinBox::down-button {"
    " subcontrol-origin: margin; width: 0px; height: 0px; border: none; }"
    + theme.combo_arrow_rule("#streamCard QComboBox")
    + _leaf_rule()
)


log = logging.getLogger(__name__)

PASTE_BOTH = ("tiktok",)  # places whose server changes from stream to stream, with the key copied beside it
# (user 2027-01-02, "Get Key, then fill on copy") TikTok's own page with the Server URL and Stream Key, opened in the
# browser; only TikTok's page as TikTok made it, nothing read from it or pressed on it by SprigCast
GET_KEY_URLS = {"tiktok": "https://livecenter.tiktok.com/producer"}
WATCH_S = 300  # after Get Key: how long a copy of the Server URL or Stream Key fills its box by itself
# (Petal) a copy fills a box by itself only when it is shaped like TikTok's own: a password or a word from chat copied
# meanwhile never lands in Stream Key. Paste, pressed on purpose, takes any one word.
KEY_SHAPES = {"tiktok": ("stream-",)}


def looks_like_key(service: str, key: str) -> bool:
    return any(key.startswith(start) and len(key) > len(start) + 4 for start in KEY_SHAPES.get(service, ()))


def split_paste(text: str) -> tuple[str, str]:
    """What was copied, as (server, key): an rtmp(s):// address is the server, a word without spaces the key, and
    the two copied together (either order, on lines or with spaces between) fill both. ("", "") for anything else:
    a sentence, a web address, nothing."""
    words = (text or "").split()
    if not words or len(words) > 6:
        return "", ""
    servers = [w for w in words if w.lower().startswith(("rtmp://", "rtmps://"))]
    rest = [w for w in words if w not in servers and "://" not in w and not w.endswith(":")]
    # (a label copied with them, "Server URL:" / "Stream Key:", is left out above)
    rest = [w for w in rest if w.lower() not in ("server", "url", "stream", "key")]
    if len(servers) > 1 or len(rest) > 1:
        return "", ""
    return (servers[0] if servers else ""), (rest[0] if rest else "")

NEW_PLACE = "New place"
PICK_SERVICE = "Pick a service"
ALL_PLACES = "__all__"  # the Service box's last line: opens the list of every place


def place_card_text(output: Output) -> str:
    """Two lines for a place card: the service, then shape and quality (and off)."""
    service = SERVICES.get(output.service or "custom", SERVICES["custom"])
    detail = tr(output.canvas.capitalize())
    if output.enhanced and output.service == "twitch":
        detail += tr(" · Enhanced")
    elif output.size:
        detail += f" · {min(output.size)}p"  # the short side, as 720p is said (Dew's sweep 22: Vertical · 1280p)
    if output.bandwidth_test and service.bandwidth_test:
        detail += tr(" · Test")
    if not output.enabled:
        detail += tr(" · Off")
    return f"{output.name.strip() or service.label}\n{detail}"


class StreamPage(QWidget):
    """Edits copies of the collection's stream outputs; apply_to() writes them back and saves keys."""

    def __init__(self, collection: SceneCollection, parent: QWidget | None = None, later: bool = False):
        """later: only the list of places is made now; the caller makes the rest with take_part(), PARTS times,
        a tick apart (Settings: the whole page at once held the window 399 ms on the PC while live,
        2026-11-21). Anything that needs the form makes what's left first (finish)."""
        super().__init__(parent)
        self.setStyleSheet(PAGE_STYLE)
        self.collection = collection
        self.outputs = [o.model_copy() for o in collection.outputs if o.type == "stream"]
        self.other_paths_ids: set[str] = set()  # places in other paths (their ids name their keys)
        # Keys are read from the password store when a place is first shown, not all up front: each read can
        # take a while on Windows, and opening a place from Live waited for every one (2026-11-17).
        self.keys: dict[str, str] = {}
        self._saved_keys: dict[str, str | None] = {}  # what the store held (None: never read); only changes are written
        self._loading = False
        self._unpicked: set[str] = set()  # places just added: no service chosen yet, nothing filled in
        self._waits_for_key: set[str] = set()  # (B3) Custom RTMP places held off until their key is in
        self._error_for = ""  # the place the last sign-in error belongs to
        self.live_ids: set[str] = set()  # the places sending right now (set_live)
        self._expert = False
        self._in_part = self._built = self._begun = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        _FORMS.clear()

        # Left: the places you stream to, as cards, with "+ Add place" right under the last one (the list is as tall
        # as its cards, so the button never scrolls away; with many places the list scrolls above it).
        left = QVBoxLayout()
        left.setSpacing(10)
        title = QLabel(tr("PLACES"))
        title.setObjectName("streamListTitle")
        left.addWidget(title)
        self.list = QListWidget()
        self.list.setObjectName("placeCards")
        self.list.setFixedWidth(220)
        self.list.setFrameShape(QListWidget.Shape.NoFrame)
        self.list.setIconSize(QSize(CARD_TILE, CARD_TILE))
        self.list.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)
        self.list.currentRowChanged.connect(self._load)
        self.list.model().rowsInserted.connect(lambda *_: self._fit_list())
        self.list.model().rowsRemoved.connect(lambda *_: self._fit_list())
        # Drag a place to a new spot in the list (the order Live's Destinations shows them in too); Alt+Up and
        # Alt+Down do the same from the keyboard.
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setDragDropOverwriteMode(False)
        self.list.setToolTip(tr("Drag to reorder"))
        self.list.model().rowsMoved.connect(lambda *_: self._order_changed())
        self.list.model().rowsInserted.connect(lambda *_: self._order_changed())  # (a drop done as take and put)
        for keys, step in (("Alt+Up", -1), ("Alt+Down", 1)):
            shortcut = QShortcut(QKeySequence(keys), self.list)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda step=step: self.move_place(step))
        left.addWidget(self.list)
        self.add_button = QPushButton(tt("+ Add place"))
        self.add_button.setObjectName("streamAdd")
        self.add_button.setFixedWidth(220)
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setToolTip(tr("Add another place to stream"))
        self.add_button.clicked.connect(self._add)
        left.addWidget(self.add_button)
        left.addStretch(1)
        root.addLayout(left)
        root.addSpacing(22)
        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setObjectName("streamDivider")
        root.addWidget(divider)
        root.addSpacing(6)

        self._building = self._build(root)
        if later:
            self._loading = True  # the cards now, so the list is there at once; the first is picked at the end
            for output in self.outputs:
                item = QListWidgetItem(self._card_icon(output), self._card_text(output))
                item.setData(Qt.ItemDataRole.UserRole, output.id)
                self.list.addItem(item)
            self._loading = False
        else:
            self.finish()

    PARTS = 5  # take_part() this many times makes the whole form

    def take_part(self) -> None:
        """Make the next part of the form (nothing once it's all made)."""
        if self._in_part:
            return
        self._in_part = self._begun = True
        try:
            next(self._building, None)
        finally:
            self._in_part = False

    def finish(self) -> None:
        """Make whatever of the form is still to come, now."""
        if self._in_part:
            return
        self._in_part = self._begun = True
        try:
            for _ in self._building:
                pass
        finally:
            self._in_part = False

    def _build(self, root):
        """The form on the right, a part at each step: the heading and Account; Server and key and Picture;
        Twitch Enhanced Broadcasting and Extras; all of it put on the page; then the first place shown."""
        collection = self.collection
        # Right: the chosen place, scrolling on its own.
        self.form_widget = QWidget()
        groups = QVBoxLayout(self.form_widget)
        groups.setContentsMargins(18, 2, 14, 12)
        groups.setSpacing(16)
        hero = QHBoxLayout()
        hero.setSpacing(12)
        self.hero_logo = QLabel()  # V1: the place's own logo before its name
        self.hero_logo.setFixedSize(28, 28)
        self.hero_logo.setStyleSheet("background: transparent;")
        hero.addWidget(self.hero_logo)
        self.hero = _heading("", 22)
        hero.addWidget(self.hero, 1)
        # Twitch's bandwidth test, up top beside Go live here so it's found at once (it sat in Extras).
        self.bandwidth_test = Switch()
        self.bandwidth_test.setToolTip(tr("On: the stream reaches Twitch so you can check it, but viewers don't see it"))
        self.bandwidth_test.toggled.connect(self._edited)
        self.bandwidth_label = QLabel(tt("Test only"))
        self.bandwidth_label.setObjectName("streamMuted")
        self.bandwidth_label.setToolTip(self.bandwidth_test.toolTip())
        self.enabled = Switch()
        self.enabled.setToolTip(tr("On: Go live sends here. Off: skipped."))
        self.enabled.toggled.connect(self._edited)
        self.enabled_label = QLabel(tt("Active"))
        self.enabled_label.setObjectName("streamMuted")
        # Two lines rather than a page wider than its window ("Salir en directo aquí" with Linux's fonts).
        for label in (self.bandwidth_label, self.enabled_label):
            label.setWordWrap(True)
        # V1 (place gear v9): Go live here first, then Twitch's Test only.
        hero.addWidget(self.enabled_label)
        hero.addWidget(self.enabled)
        hero.addSpacing(6)
        hero.addWidget(self.bandwidth_label)
        hero.addWidget(self.bandwidth_test)
        self.remove_button = QPushButton(tt("Remove"))
        self.remove_button.setObjectName("streamRemove")
        self.remove_button.setToolTip(tr("Remove this place (and its saved stream key)"))
        self.remove_button.clicked.connect(self._remove)  # (V1: at the foot of the place, as in the gear mockup)
        groups.addLayout(hero)
        # A place that is sending right now can't be changed: its switch on the Live screen ends just that one.
        self.live_note = QLabel(tr("Live now. Switch it off in Destinations to change it."))
        self.live_note.setObjectName("streamWarn")
        self.live_note.hide()
        groups.addWidget(self.live_note)
        groups.addSpacing(2)

        # Account: which service and how SprigCast signs in.
        destination, form = _section(tt("Connection"))  # V1: account, server and key in one card
        self.service = QComboBox()
        self.service.addItem(tr(PICK_SERVICE), "")  # a new place starts here: you choose, nothing is assumed
        self.service.setIconSize(QSize(18, 18))
        # The five everyday places and Custom RTMP; the rest are behind "Show all…" (a searchable A to Z list).
        for key in (*TOP_SERVICES, "custom"):
            label = SERVICES[key].label
            self.service.addItem(platform_logos.icon(key, 18, "RT" if key == "custom" else label[:2]), tr(label), key)
        self.service.addItem(tr(SHOW_ALL), ALL_PLACES)
        self._service_was = 0
        self.service.currentIndexChanged.connect(self._service_picked)
        form.addRow(tt("Service"), self.service)
        self._account_form = form
        self.server = QLineEdit()
        self.server.setPlaceholderText(tr("rtmp://… or rtmps://…"))
        self.server.textEdited.connect(self._edited)
        # (Dew, build 18, B3; Petal) a Custom RTMP place's own name, first in its card
        self.place_name = QLineEdit()
        self.place_name.setPlaceholderText(tr("My Server"))
        self.place_name.setAccessibleName(tt("Name"))
        self.place_name.setMaxLength(40)
        self.place_name.textEdited.connect(self._edited)
        # Twitch: connect the account instead of pasting the key.
        self.twitch_row = WrapRow()
        twitch = self.twitch_row.box
        self.twitch_label = QLabel()
        self.twitch_label.setTextFormat(Qt.TextFormat.RichText)  # (a green chip with the account when connected)
        self.twitch_button = QPushButton()
        self.twitch_button.clicked.connect(self._twitch_clicked)
        self.twitch_sign_out = QPushButton(tt("Sign out"))
        self.twitch_sign_out.setStyleSheet(theme.REMOVE_PILL)  # (user 2026-12-02: Sign out has colour: red, as Remove)
        self.twitch_sign_out.clicked.connect(lambda: self._sign_out("twitch"))
        twitch.addWidget(self.twitch_button, 0, Qt.AlignmentFlag.AlignLeft)
        twitch.addWidget(self.twitch_label, 0, Qt.AlignmentFlag.AlignLeft)
        twitch.addStretch(1)
        self.twitch_reconnect = _reconnect_button()  # (user 2026-12-05) a fresh sign-in without signing out
        self.twitch_reconnect.clicked.connect(self._twitch_reconnect)
        twitch.addWidget(self.twitch_reconnect, 0, Qt.AlignmentFlag.AlignRight)
        twitch.addWidget(self.twitch_sign_out, 0, Qt.AlignmentFlag.AlignRight)
        # V1 mockup: the account line spans the card (no "Account" label); the label is kept, never shown.
        self._spare = QWidget()  # never shown: holds what the V1 layout leaves out
        self.account_label = QLabel(tr("Account"), self._spare)
        form.addRow(self.twitch_row)
        self.use_account = Switch()
        self.use_account.setToolTip(tr("Get the stream key from my Twitch account when I go live"))
        self.use_account.setAccessibleName(tr("Use my account's key"))
        self.use_account.toggled.connect(self._edited)
        # V1 mockup: "Use my account's key" on the left, its switch at the card's right edge.
        self.use_account_row = QWidget()
        ua = QHBoxLayout(self.use_account_row)
        ua.setContentsMargins(0, 0, 0, 0)
        use_label = QLabel(tt("Use my account's key"))
        use_label.setObjectName("streamStrong")
        ua.addWidget(use_label)
        ua.addStretch(1)
        ua.addWidget(self.use_account)
        form.addRow(self.use_account_row)
        self.key_row = QWidget()
        key_row = QHBoxLayout(self.key_row)
        key_row.setContentsMargins(0, 0, 0, 0)
        self.key = QLineEdit()
        self.key.setAccessibleName(tt("Stream key"))  # (Dew, build 18) in a row of its own: no label reads it out
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.textEdited.connect(self._edited)
        from sprigcast.app import icons

        # V1: an eye inside the key box shows or hides it
        eye = self.key.addAction(icons.icon("eye", theme.MUTED, 16), QLineEdit.ActionPosition.TrailingPosition)
        eye.setCheckable(True)
        eye.setToolTip(tr("Show"))
        eye.toggled.connect(
            lambda on: self.key.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        )
        self.show_key = eye
        key_row.addWidget(self.key)
        # (user 2027-01-02) TikTok gives its Server URL and Stream Key to copy for each stream: one Paste puts what
        # was copied in the right box, so a second press after copying the other fills that one too
        from sprigcast.app.settings_pages import _pill

        self.paste_button = _pill("Paste")  # (Petal) the small raised neutral button, as Away Mode's Settings
        self.paste_button.setToolTip(tr("Paste the Server URL or Stream Key"))
        self.paste_button.setAccessibleName(tr("Paste the Server URL or Stream Key"))
        self.paste_button.clicked.connect(self._paste_clicked)
        self.paste_button.hide()
        key_row.addWidget(self.paste_button)
        # (user 2027-01-02) Get Key opens TikTok's page; for a few minutes after, copying the Server URL or Stream
        # Key there fills its box here, so no Paste press is needed
        self.get_key_button = _pill("Get Key", theme.APPLY_COLORS)  # (Petal pick 1) Get Key is sky everywhere
        self.get_key_button.setToolTip(tr("Open TikTok's page with your Server URL and Stream Key"))
        self.get_key_button.setAccessibleName(tr("Get Key"))
        self.get_key_button.clicked.connect(self._get_key_clicked)
        self.get_key_button.hide()
        key_row.addWidget(self.get_key_button)
        self._watch: dict | None = None  # {"id": place, "left": {"server", "key"}} while copies fill the boxes
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.timeout.connect(lambda: self._stop_watching("5 minutes went by"))
        key_row.addStretch(1)
        # YouTube and Kick: sign in to fetch the key; the place then says who it's signed in as.
        self.signin_row = QWidget()
        signin = QHBoxLayout(self.signin_row)
        signin.setContentsMargins(0, 0, 0, 0)
        self.sign_in_button = QPushButton(tt("Sign in"))
        self.sign_in_button.setToolTip(tr("Sign in to fill in the stream key"))
        self.sign_in_button.clicked.connect(self._sign_in_clicked)
        self.signin_state = QLabel()
        self.signin_state.setTextFormat(Qt.TextFormat.RichText)
        self.sign_out_button = QPushButton(tt("Sign out"))
        self.sign_out_button.setStyleSheet(theme.REMOVE_PILL)  # (user 2026-12-02: Sign out has colour: red, as Remove)
        self.sign_out_button.clicked.connect(lambda: self._sign_out(self._current_service()))
        signin.setSpacing(12)
        signin.addWidget(self.sign_in_button)
        signin.addWidget(self.signin_state)
        signin.addStretch(1)
        self.reconnect_button = _reconnect_button()
        self.reconnect_button.clicked.connect(lambda: self._sign_in_clicked(again=True))
        signin.addWidget(self.reconnect_button)
        signin.addWidget(self.sign_out_button)
        self.signin_label = QLabel(tr("Account"), self._spare)  # (V1: the account line spans the card)
        form.addRow(self.signin_row)
        self.signin_error = QLabel()
        self.signin_error.setWordWrap(True)
        self.signin_error.setObjectName("streamWarn")
        self.signin_error.hide()
        form.addRow("", self.signin_error)
        self._connection = destination
        groups.addWidget(destination)

        yield
        # Server and key: where the stream goes, in the same Connection card (V1), under the account.
        self._key_section = QWidget()
        self._key_section.setObjectName("keySection")  # (by name: a bare rule also cleared the fields' white)
        self._key_section.setStyleSheet("#keySection { background: transparent; }")
        form = QFormLayout(self._key_section)
        form.setContentsMargins(26, 0, 26, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        _FORMS.append(form)
        self._key_form = form
        from sprigcast.app.card import snug_text

        # (user 2026-12-10) the server box as wide as its address, not across the card; the key box beside the
        # same width, so the two line up
        snug_text(self.server, least=320, most=420)
        self.server.textChanged.connect(lambda *_: self.key.setFixedWidth(self.server.minimumWidth()))
        self.key.setFixedWidth(self.server.minimumWidth())
        form.addRow(tt("Name"), self.place_name)
        form.addRow(tt("Server"), self.server)
        self.key_label = QLabel(tt("Stream key"))
        form.addRow(tr(self.key_label), self.key_row)
        self.help = QLabel()
        self.help.setWordWrap(True)
        self.help.setObjectName("streamMuted")
        form.addRow("", self.help)
        # (user 01-02 "Yes to all", Petal pick 1) a place you sign in to: Server and Stream Key fold under one row, open
        # by themselves for a typed key, a place with no sign-in, or the key that Fix or Get Key brought you to
        self.key_fold = QPushButton(tt("Use a Stream Key Instead"))
        self.key_fold.setObjectName("keyFold")
        self.key_fold.setCheckable(True)
        self.key_fold.setAutoDefault(False)
        self.key_fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.key_fold.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the arrow at the far right
        self.key_fold.setStyleSheet(f"QPushButton#keyFold {{ background: transparent; border: none; padding: 0px;"
                                    f" color: {theme.TEXT_BRIGHT}; font-weight: 700; text-align: right; }}"
                                    f"QPushButton#keyFold:hover {{ background: {theme.RAISED}; }}")
        self.key_fold.toggled.connect(self._key_folded)
        self.key_open_ids: set[str] = set()  # places whose key boxes are open (Fix, Get Key, or pressed)
        self._fold_said: dict[str, bool] = {}
        self._account_form.addRow(self.key_fold)  # (Petal) a row like Account's: same edge, spacing and height
        self._connection.layout().addWidget(self._key_section)

        # Picture: what this place gets from its canvas.
        video, form = _section(tt("Picture"))
        self.canvas = QComboBox()
        for canvas in collection.canvases:
            self.canvas.addItem(tr("{value} ({width}×{height})", value=canvas.id.capitalize(), width=canvas.width, height=canvas.height), canvas.id)
        self.canvas.currentIndexChanged.connect(self._canvas_changed)
        # V1: the canvases as a Horizontal | Vertical switch (the box stays as the list behind it, and is shown
        # instead when there are more canvases than fit)
        self.canvas_seg = Segment([(c.id, tr(c.id.capitalize())) for c in collection.canvases],
                                  lambda cid: self.canvas.setCurrentIndex(max(0, self.canvas.findData(cid))))
        self.canvas.currentIndexChanged.connect(lambda _i: self.canvas_seg.pick(self.canvas.currentData()))
        canvas_row = QWidget()
        cl = QHBoxLayout(canvas_row)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.canvas_seg)
        cl.addWidget(self.canvas, 1)
        if len(collection.canvases) <= 3:
            self.canvas.hide()
            cl.addStretch(1)
        else:
            self.canvas_seg.hide()
        form.addRow(tt("Canvas"), canvas_row)
        self.size_box = QComboBox()
        self.size_box.currentIndexChanged.connect(self._edited)
        self.fps = QComboBox()
        self.fps.currentIndexChanged.connect(self._edited)
        size_row = QWidget()  # V1: size and frame rate side by side
        sl = QHBoxLayout(size_row)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        sl.addWidget(self.size_box)  # (snug to their choices, as every short drop-down: _fill_size_and_fps)
        rate_label = QLabel(tt("FPS"))  # Size and FPS: two picks, each with its name
        rate_label.setStyleSheet("font-weight: 600;")
        sl.addSpacing(8)
        sl.addWidget(rate_label)
        sl.addWidget(self.fps)
        sl.addStretch(1)
        self.size_box.setAccessibleName(tr("Resolution"))
        self.fps.setAccessibleName(tr("Frame rate"))
        form.addRow(tt("Size"), size_row)
        self.bitrate = QSpinBox()
        self.bitrate.setRange(500, 50000)
        self.bitrate.setSingleStep(500)
        self.bitrate.setGroupSeparatorShown(False)  # (user 2026-12-04) one plain number: 4500, not "4,500"
        self.bitrate.valueChanged.connect(self._edited)
        self.video_note = QLabel(tr("Encoder and quality are on the Quality tab."))
        self.video_note.setWordWrap(True)
        self.video_note.setObjectName("streamMuted")
        self.auto_bitrate = Switch()  # V1: Auto-pilot beside the bitrate
        self.auto_bitrate.setToolTip(tr("When your upload can't keep up, lower the bitrate smoothly instead of "
                                     "dropping frames, then climb back to this bitrate once it recovers"))
        self.auto_bitrate.setAccessibleName(tr("Auto-pilot bitrate"))
        self.auto_bitrate.toggled.connect(self._edited)
        bitrate_row = QWidget()
        bl = QHBoxLayout(bitrate_row)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(10)
        from sprigcast.app.card import snug_number, snug_text

        snug_number(self.bitrate, "50000", least=96)  # snug to its biggest number, not across the card
        bl.addWidget(self.bitrate)
        kbps = QLabel(tr("kbps"))  # brand: units sit outside the box
        kbps.setStyleSheet("font-weight: 600;")
        bl.addWidget(kbps)
        bl.addSpacing(8)
        pilot = QLabel(tt("Auto-pilot"))
        pilot.setToolTip(self.auto_bitrate.toolTip())
        pilot.setStyleSheet("font-weight: 600;")
        bl.addWidget(pilot)
        bl.addWidget(self.auto_bitrate)
        bl.addStretch(1)
        form.addRow(tt("Bitrate"), bitrate_row)
        self.bitrate.setAccessibleName(tt("Bitrate"))  # (Dew, build 18) the row's label names the row, not the box
        # The sound this place sends (Root PR 1372, Game Awards co-stream): everything, or VOD-safe so YouTube's
        # live Content ID never hears the show. Hidden with Twitch Enhanced, which always sends everything.
        self.audio = QComboBox()
        self.audio.addItem(tt("Everything"), "stream")
        self.audio.addItem(tt("VOD-safe"), "vod")
        self.audio.setAccessibleName(tr("Sound"))
        self.audio.setToolTip(tr("VOD-safe leaves out sounds with VOD-safe off (Audio page), so YouTube never hears the show."))
        self.audio.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.audio.currentIndexChanged.connect(self._edited)
        audio_row = QWidget()
        al = QHBoxLayout(audio_row)
        al.setContentsMargins(0, 0, 0, 0)
        al.addWidget(self.audio)
        al.addStretch(1)
        audio_row.setToolTip(self.audio.toolTip())
        form.addRow(tt("Sound"), audio_row)
        self._audio_row, self._picture_form = audio_row, form
        self.limits = QLabel()  # what the service takes at most (shown with or without Expert settings)
        form.addRow("", self.limits)
        # Ignore the place's limits: an Expert setting (V1; shown anyway while it's on)
        self.ignore_recommendations = Switch()
        self.ignore_recommendations.toggled.connect(self._edited)
        self.ignore_label = QLabel(tr("Ignore the service's limits"))
        self.ignore_label.setStyleSheet("font-weight: 600;")
        self._extras_section = QWidget()
        il = QHBoxLayout(self._extras_section)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(10)
        il.addWidget(self.ignore_label)
        il.addWidget(self.ignore_recommendations)
        il.addStretch(1)
        form.addRow("", self._extras_section)
        form.addRow("", self.video_note)
        self.video_box = video
        groups.addWidget(video)
        self._picture_section = video

        yield
        # Twitch Enhanced Broadcasting: Twitch picks several qualities for this PC, all sent at once.
        self.enhanced_box, form = _section(tt("Enhanced Broadcasting"))
        intro = QLabel(
            tr("Twitch picks your stream qualities, and can take a vertical version too. "
            "Turning this on sends Twitch details about your PC and software. "
            '<a href="https://help.twitch.tv/s/article/multiple-encodes">Learn More</a>')
        )
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        intro.setObjectName("streamMuted")
        self.enhanced_intro = intro
        form.addRow(intro)
        self.enhanced = Switch()  # V1: the card's own switch, in its title row
        self.enhanced.setAccessibleName(tr("Enable Enhanced Broadcasting"))
        self.enhanced.setToolTip(tr("Enable Enhanced Broadcasting"))
        self.enhanced.toggled.connect(self._edited)
        self.enhanced_box.layout().itemAt(0).layout().addWidget(self.enhanced)
        # Let Twitch choose (V1 gear v6): one switch for what were two Auto ticks. The ticks stay, unseen, so a
        # place saved with only one of them on loads as it was (the switch then shows off).
        self.enhanced_kbps_auto, self.enhanced_kbps = QCheckBox(tt("Auto")), QSpinBox()
        self.enhanced_kbps.setRange(0, 100000)
        self.enhanced_kbps.setSingleStep(500)
        self.enhanced_kbps.setGroupSeparatorShown(False)  # (user 2026-12-04) 8000, not "8,000"
        self.enhanced_tracks_auto, self.enhanced_tracks = QCheckBox(tt("Auto")), QSpinBox()
        self.enhanced_tracks.setRange(0, 5)
        self.let_twitch = Switch()
        self.let_twitch.setAccessibleName(tr("Let Twitch choose"))
        self.let_twitch.setToolTip(tr("Twitch picks the bandwidth and how many qualities to send"))
        self.let_twitch.toggled.connect(self._let_twitch)
        let_row = QWidget()  # the words and the switch on one line, across the card (as the mockup)
        ll = QHBoxLayout(let_row)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        let_label = QLabel(tt("Let Twitch choose"))  # (Petal 410) Title Case, its switch at the row's right edge
        let_label.setObjectName("streamStrong")
        ll.addWidget(let_label)
        ll.addStretch(1)
        ll.addWidget(self.let_twitch)
        form.addRow(let_row)
        form.addRow(tt("Bandwidth"), self._auto_row(self.enhanced_kbps_auto, self.enhanced_kbps, 8000))
        self._tracks_row = self._auto_row(self.enhanced_tracks_auto, self.enhanced_tracks, 3)
        self._tracks_row.setParent(self.enhanced_box)  # the number behind Qualities: kept, never shown
        self._tracks_row.hide()
        self.qualities = Segment([(n, str(n)) for n in range(1, 6)], self._pick_qualities, fill=True)
        self.qualities.setToolTip(tr("How many qualities Twitch gets at most"))
        self.enhanced_tracks.valueChanged.connect(lambda n: self.qualities.pick(n or None))
        form.addRow(tt("Qualities"), self.qualities)
        self.extra_canvas = QComboBox()
        self.extra_canvas.addItem(tr("None"), "")
        for canvas in collection.canvases:
            if canvas.height > canvas.width:
                self.extra_canvas.addItem(tr("{value} ({width}×{height})", value=canvas.id.capitalize(), width=canvas.width, height=canvas.height), canvas.id)
        self.extra_canvas.currentIndexChanged.connect(self._edited)
        self.size_box.currentIndexChanged.connect(self._name_extra_canvas)
        self.canvas.currentIndexChanged.connect(self._name_extra_canvas)
        extra_row = QWidget()  # snug to its choices (_name_extra_canvas), not across the card
        xl = QHBoxLayout(extra_row)
        xl.setContentsMargins(0, 0, 0, 0)
        xl.addWidget(self.extra_canvas)
        xl.addStretch(1)
        self._extra_row = extra_row
        form.addRow(tt("Extra canvas"), extra_row)
        # Twitch's vertical (dual format): hidden when it's switched off (SPRIGCAST_TWITCH_VERTICAL=0).
        from sprigcast.output.enhanced import vertical_allowed

        form.setRowVisible(extra_row, vertical_allowed())
        self.enhanced_note = QLabel(
            tr("Twitch sets sizes and bitrates; the Video settings above are the fallback. Needs an NVIDIA or Intel Arc GPU.")
            if sys.platform != "darwin" else
            tr("Twitch sets sizes and bitrates; the Video settings above are the fallback. Works on Macs with an Apple chip.")
        )
        self.enhanced_note.setWordWrap(True)
        self.enhanced_note.setObjectName("streamMuted")
        form.addRow("", self.enhanced_note)
        groups.addWidget(self.enhanced_box)
        from sprigcast.output.enhanced import INTEL_MAC

        self.intel_mac_note = QLabel(tr(INTEL_MAC) + " " + tr("Twitch gets the horizontal canvas as one quality."))
        self.intel_mac_note.setWordWrap(True)
        self.intel_mac_note.setObjectName("streamMuted")
        self.intel_mac_note.hide()
        groups.addWidget(self.intel_mac_note)

        # (V1: no Extras card. Ignore limits sits in Picture, an Expert setting; keys are kept in the system's
        # credential store, never in the scenes file.)
        self.key.setToolTip(tr("Kept in your system's credential store, never in the scenes file."))

        yield
        foot = QHBoxLayout()
        foot.addWidget(self.remove_button)
        foot.addStretch(1)
        groups.addLayout(foot)
        groups.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setObjectName("streamScroll")
        self.form_widget.setObjectName("streamForm")
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidget(self.form_widget)
        root.addWidget(scroll, 1)
        _line_up_labels(_FORMS)
        _FORMS.clear()

        self._built = True
        yield
        self._refresh_list(max(0, self.list.currentRow()))
        if self.__dict__.pop("_add_when_built", False):
            self._add()
        if self._expert:  # asked for while the form was still being made
            self.set_expert(True)

    def set_enabled(self, output_id: str, on: bool) -> None:
        """A place's switch on its card outside this form (Destinations' cards)."""
        output = next((o for o in self.outputs if o.id == output_id), None)
        if output is not None and output.id not in self.live_ids:
            output.enabled = bool(on)
            self.show_outputs()

    def place_at(self, output_id: str, to: int) -> None:
        """Move a place to another spot in the list (the order Live's Destinations shows them in too)."""
        output = next((o for o in self.outputs if o.id == output_id), None)
        if output is None:
            return
        shown = self._current()
        self.outputs.remove(output)
        self.outputs.insert(max(0, min(to, len(self.outputs))), output)
        self._loading = True  # the same places in a new order: nothing to load
        self.list.clear()
        for each in self.outputs:
            item = QListWidgetItem(self._card_icon(each), self._card_text(each))
            item.setData(Qt.ItemDataRole.UserRole, each.id)
            self.list.addItem(item)
        if shown is not None:
            self.list.setCurrentRow(self.outputs.index(shown))
        self._loading = False

    def show_outputs(self) -> None:
        """The places changed outside this form: the cards' words and the shown place follow."""
        for row, output in enumerate(self.outputs):
            if self.list.item(row) is not None:
                self.list.item(row).setText(self._card_text(output))
        if self._built:
            self._load(self.list.currentRow())

    def set_expert(self, on: bool) -> None:
        """Extras (bandwidth test, ignoring the service's recommendations) are expert rows."""
        self._expert = on
        if not self._built:
            return  # shown as asked once the form is made
        output = self._current()
        unpicked = output is not None and output.id in self._unpicked
        self._show_unpicked(unpicked)
        if output is not None and not unpicked:
            # Showing the rows again brought back every account row at once: Twitch's "Connected as" and, under
            # it, YouTube and Kick's Sign in / Sign out (2026-11-19, with Expert settings on). Only this
            # service's row stays.
            self._show_service(output)

    def _auto_row(self, auto: QCheckBox, spin: QSpinBox, start: int) -> QWidget:
        """A number box with an unseen "Auto" tick behind it (ticked means 0: let Twitch decide), set by the one Let
        Twitch choose switch (V1)."""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        auto.setParent(row)
        auto.hide()
        layout.addWidget(spin, 1)
        if spin is getattr(self, "enhanced_kbps", None):
            from sprigcast.app.card import unit_after

            layout.addWidget(unit_after("kbps"))  # (Petal B5 21) beside the box, not in it
        layout.addStretch(1)
        spin.setSpecialValueText(tr("Set by Twitch"))  # 0 is Auto: never "0 Kbps" in the box
        # (user 2026-12-03, PC) wide enough for "Set by Twitch" in bold, measured with this PC's own font, plus
        # its padding and a little air: a fixed 130 px cut the words off on Windows.
        from PySide6.QtGui import QFont, QFontMetrics

        bold = QFont(spin.font())
        bold.setWeight(QFont.Weight.Bold)
        metrics = QFontMetrics(bold)
        widest = max(metrics.horizontalAdvance(spin.specialValueText()),
                     metrics.horizontalAdvance(spin.textFromValue(spin.maximum()) + spin.suffix()))
        spin.setMinimumWidth(max(130, round(widest * 1.1) + 2 * 14 + 6))

        def toggled(on: bool) -> None:
            spin.setEnabled(not on)
            if on:
                spin.setValue(0)
            elif not spin.value() and not self._loading:
                spin.setValue(start)  # a sensible first value instead of 0 (which means Auto)

        auto.toggled.connect(toggled)
        auto.toggled.connect(self._edited)
        spin.valueChanged.connect(self._edited)
        return row

    def _let_twitch(self, on: bool) -> None:
        """Let Twitch choose: both Auto ticks at once (the bandwidth and how many qualities)."""
        if self._loading:
            return
        for auto in (self.enhanced_kbps_auto, self.enhanced_tracks_auto):
            auto.setChecked(on)

    def _pick_qualities(self, n: int) -> None:
        if self.enhanced_tracks_auto.isChecked():
            self.enhanced_tracks_auto.setChecked(False)  # picking a number is choosing yourself
        self.enhanced_tracks.setValue(n)

    # List ------------------------------------------------------------------------

    def _refresh_list(self, row: int) -> None:
        self._loading = True
        self.list.clear()
        for output in self.outputs:
            item = QListWidgetItem(self._card_icon(output), self._card_text(output))
            item.setData(Qt.ItemDataRole.UserRole, output.id)
            self.list.addItem(item)
        self._loading = False
        self.form_widget.setEnabled(bool(self.outputs))
        if not self.outputs:
            self.hero.setText(tr("Nothing here yet. Press + Add."))
        if self.outputs:
            self.list.setCurrentRow(max(0, min(row, len(self.outputs) - 1)))

    def _order_changed(self) -> None:
        """A place was dragged to a new spot: the places follow the list's order, and the one dragged stays picked."""
        by_id = {o.id: o for o in self.outputs}
        ids = [self.list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.list.count())]
        if self._loading or sorted(ids) != sorted(by_id) or ids == [o.id for o in self.outputs]:
            return  # the list being filled, or nothing moved
        self.outputs[:] = [by_id[i] for i in ids]
        self._load(self.list.currentRow())

    def move_place(self, step: int) -> None:
        """The picked place one spot up (-1) or down (1)."""
        self.finish()
        row = self.list.currentRow()
        to = row + step
        if not (0 <= row < len(self.outputs) and 0 <= to < len(self.outputs)):
            return
        self.outputs.insert(to, self.outputs.pop(row))
        self._refresh_list(to)

    def _current(self) -> Output | None:
        row = self.list.currentRow()
        return self.outputs[row] if 0 <= row < len(self.outputs) else None

    def select_output(self, output_id: str) -> None:
        row = next((i for i, o in enumerate(self.outputs) if o.id == output_id), None)
        if row is None:
            return
        if not self._built:
            # Its card is picked now and its form filled in when the form is made: making the rest at once
            # here was the whole page in one go again, each time a place was opened from Live (2026-11-21).
            self.list.blockSignals(True)
            self.list.setCurrentRow(row)
            self.list.blockSignals(False)
            return
        self.list.setCurrentRow(row)

    def load_from(self, collection: SceneCollection) -> None:
        """The places as they're saved now (one was changed in its pop-up over this page)."""
        self.collection = collection
        self.outputs = [o.model_copy() for o in collection.outputs if o.type == "stream"]
        self.keys, self._saved_keys = {}, {}
        self._unpicked.clear()
        self._list_again()

    def _list_again(self) -> None:
        shown = self.list.currentRow()
        self._loading = True
        self.list.clear()
        for each in self.outputs:
            item = QListWidgetItem(self._card_icon(each), self._card_text(each))
            item.setData(Qt.ItemDataRole.UserRole, each.id)
            self.list.addItem(item)
        self.list.setCurrentRow(min(max(0, shown), len(self.outputs) - 1))
        self._loading = False
        if self._built:
            self._load(self.list.currentRow())

    def add_place(self, key: str) -> str:
        """A new place on `key`'s platform with its usual settings, on and not saved yet: its id. (Settings: its
        pop-up fills in the rest.)"""
        from sprigcast.output import twitch_auth

        output_id, service = self._new_id(), SERVICES[key]
        canvases = self.collection.canvases
        canvas = next((c for c in canvases if c.id == service.canvas), canvases[0])
        size = preset_size(service, canvas)
        self.outputs.append(Output(
            id=output_id, type="stream", service=key, canvas=canvas.id, key_ref=f"sprigcast/{output_id}", enabled=True,
            size=None if size == (canvas.width, canvas.height) else size, fps=None if service.fps >= canvas.fps else service.fps,
            bitrate_kbps=service.kbps, twitch_account=key == "twitch" and bool(twitch_auth.connected_account())))
        self._list_again()
        return output_id

    def drop(self, output_id: str) -> None:
        """Take a place that was never saved off the list."""
        self.outputs = [o for o in self.outputs if o.id != output_id]
        self._list_again()

    def _new_id(self) -> str:
        taken = {o.id for o in self.outputs} | {o.id for o in self.collection.outputs} | self.other_paths_ids
        n = 1
        while f"out-{n}" in taken:
            n += 1
        return f"out-{n}"

    def add_output(self) -> None:
        if not self._built:
            self._add_when_built = True  # (a new place needs the form: added as soon as it's made)
            return
        self._add()

    def _add(self) -> None:
        self.finish()
        output_id = self._new_id()
        # Blank: no service until you pick one (it then fills in that service's usual settings).
        self.outputs.append(Output(id=output_id, type="stream", service=None, canvas="horizontal",
                                   key_ref=f"sprigcast/{output_id}", enabled=False))
        self._unpicked.add(output_id)
        self._refresh_list(len(self.outputs) - 1)

    def _remove(self) -> None:
        output = self._current()
        if output is None or output.id in self.live_ids:
            return
        self.outputs.remove(output)
        if output.key_ref:
            self._saved_keys.setdefault(output.key_ref, None)  # unread: still delete it
            self.keys[output.key_ref] = ""  # delete the saved key too
        self._refresh_list(self.list.currentRow())

    # Form ------------------------------------------------------------------------

    def set_live(self, ids) -> None:
        """The places sending right now (while live): shown, but locked until they're ended."""
        self.live_ids = set(ids)
        for row, output in enumerate(self.outputs):
            if self.list.item(row) is not None:
                self.list.item(row).setText(self._card_text(output))
        if self._built:  # (else the place shown is locked as it's loaded)
            self._lock_live()

    def _lock_live(self) -> None:
        output = self._current()
        live = output is not None and output.id in self.live_ids
        self.live_note.setVisible(live)
        for card in self.form_widget.findChildren(QFrame, "streamCard"):
            card.setEnabled(not live)
        for widget in (self.enabled, self.enabled_label, self.bandwidth_test, self.bandwidth_label,
                       self.remove_button):
            widget.setEnabled(not live)

    def _load(self, row: int) -> None:
        if self._loading:
            return
        self.finish()  # a card clicked while the form was still being made
        output = self._current()
        if output is None:
            return
        self._lock_live()
        self._loading = True
        self.enabled.setChecked(output.enabled)
        if output.id in self._unpicked:
            self.hero.setText(tr(NEW_PLACE))
            self.hero_logo.clear()
            self.service.setCurrentIndex(0)
            self.key.setText("")
            self._show_unpicked(True)
            self._loading = False
            return
        self._show_unpicked(False)
        self.hero.setText(tr(SERVICES.get(output.service or "custom", SERVICES["custom"]).label))
        self.service.setCurrentIndex(self._service_row(output.service or "custom"))
        self._service_was = self.service.currentIndex()
        self.canvas.setCurrentIndex(max(0, self.canvas.findData(output.canvas)))
        self.canvas_seg.pick(self.canvas.currentData())
        self._fill_size_and_fps(output.size, output.fps)
        self.bitrate.setValue(output.bitrate_kbps)
        self.audio.setCurrentIndex(max(0, self.audio.findData(getattr(output, "audio", "stream"))))
        self.bandwidth_test.setChecked(output.bandwidth_test)
        self.use_account.setChecked(output.twitch_account)
        self.enhanced.setChecked(output.enhanced)
        self.extra_canvas.setCurrentIndex(1 if output.enhanced_vertical and self.extra_canvas.count() > 1 else 0)
        for auto, spin, value in ((self.enhanced_kbps_auto, self.enhanced_kbps, output.enhanced_max_kbps),
                                  (self.enhanced_tracks_auto, self.enhanced_tracks, output.enhanced_max_tracks)):
            auto.setChecked(not value)
            spin.setValue(value)
            spin.setEnabled(bool(value))
        self.let_twitch.setChecked(not output.enhanced_max_kbps and not output.enhanced_max_tracks)
        self.qualities.pick(output.enhanced_max_tracks or None)
        self.ignore_recommendations.setChecked(output.ignore_recommendations)
        self.auto_bitrate.setChecked(output.auto_bitrate)
        self.key.setText(self._key_text(output))
        self._show_service(output)
        self._loading = False

    def _canvas(self):
        canvas_id = self.canvas.currentData()
        return next((c for c in self.collection.canvases if c.id == canvas_id), self.collection.canvases[0])

    def _name_extra_canvas(self, *_args) -> None:
        """The Additional canvas choice says the size it goes out at: the place's own size carries over to it (a
        720p place sends the vertical at 720x1280, not its canvas's 1080x1920)."""
        from sprigcast.output.enhanced import extra_size

        main = next((c for c in self.collection.canvases if c.id == self.canvas.currentData()), None)
        data = self.size_box.currentData() or ""
        size = tuple(int(n) for n in data.split("x")) if data else None
        for row in range(1, self.extra_canvas.count()):
            canvas = next((c for c in self.collection.canvases if c.id == self.extra_canvas.itemData(row)), None)
            if canvas is None:
                continue
            w, h = (extra_size(size, main, canvas) if main is not None else None) or (canvas.width, canvas.height)
            self.extra_canvas.setItemText(row, tr("{value} ({w}×{h})", value=canvas.id.capitalize(), w=w, h=h))
        from sprigcast.app.card import snug_combo

        snug_combo(self.extra_canvas, 120)

    def _fill_size_and_fps(self, size: tuple[int, int] | None, fps: int | None) -> None:
        """Offer sizes that keep the canvas shape and frame rates up to the canvas's."""
        canvas = self._canvas()
        loading, self._loading = self._loading, True
        self.size_box.clear()
        for w, h in sizes_for(canvas):
            native = (w, h) == (canvas.width, canvas.height)
            self.size_box.addItem(f"{w}×{h}", "" if native else f"{w}x{h}")  # (no "(canvas)": user 2026-12-02)
        index = self.size_box.findData(f"{size[0]}x{size[1]}" if size else "")
        self.size_box.setCurrentIndex(max(0, index))
        self.fps.clear()
        for rate in sorted({canvas.fps, 30} if canvas.fps > 30 else {canvas.fps}, reverse=True):
            self.fps.addItem(str(rate), (0 if rate == canvas.fps else rate))  # (no "(canvas)": user 2026-12-02)
        self.fps.setCurrentIndex(max(0, self.fps.findData(fps or 0)))
        from sprigcast.app.card import snug_combo

        snug_combo(self.size_box, 120)  # snug to their choices, as every short drop-down (user 2026-12-10)
        snug_combo(self.fps, 72)
        self._loading = loading

    def _show_service(self, output: Output) -> None:
        service = SERVICES.get(output.service or "custom", SERVICES["custom"])
        custom = (output.service or "custom") == "custom"
        if hasattr(self, "_key_form"):
            self._key_form.setRowVisible(self.place_name, custom)
        if not self.place_name.hasFocus():
            self.place_name.setText(output.name if custom else "")
        fixed = bool(service.server)
        self.server.setReadOnly(fixed)
        # a server that's the same for everyone shows filled in (and stays yours to change): only the key to paste
        self.server.setText((tr(service.server) if fixed else (output.server or service.default_server)))
        tip = service.help
        if output.bitrate_kbps > service.max_kbps:
            tip += (f"  {service.label} accepts up to {service.max_kbps} kbps"
                    + (", so SprigCast sends that much." if not output.ignore_recommendations else "."))
        self.help.setText(tr(tip))
        self.help.setProperty("tip", None)
        self.limits.setText(tr("Maximum video bitrate: {max_kbps} kbps\nMaximum audio bitrate: 320 kbps", max_kbps=service.max_kbps))
        self.limits.setVisible(not output.ignore_recommendations)
        self.bandwidth_test.setVisible(service.bandwidth_test)
        self.bandwidth_label.setVisible(service.bandwidth_test)
        is_twitch = (output.service or "") == "twitch"
        self.twitch_row.setVisible(is_twitch)
        self.account_label.setVisible(is_twitch)
        self.enhanced_box.setVisible(is_twitch and systems.has("enhanced_broadcasting"))  # Twitch: Windows + NVIDIA
        # An Intel Mac: why there's no Enhanced Broadcasting, said once under Twitch's sign-in (Maple, Mac build 21)
        self.intel_mac_note.setVisible(is_twitch and sys.platform == "darwin" and not systems.has("enhanced_broadcasting"))
        self._picture_form.setRowVisible(self._audio_row, not (is_twitch and output.enhanced))  # Enhanced: everything
        for widget in (self.enhanced_kbps_auto, self.enhanced_tracks_auto, self.extra_canvas, self.enhanced_note,
                       self.let_twitch):
            widget.setEnabled(output.enhanced)
        self.enhanced_kbps.setEnabled(output.enhanced and bool(output.enhanced_max_kbps))
        self.enhanced_tracks.setEnabled(output.enhanced and bool(output.enhanced_max_tracks))
        self.qualities.setEnabled(output.enhanced)  # a number picked while Twitch chooses: choosing yourself
        self.qualities.dim(not output.enhanced_max_tracks)
        self.let_twitch.blockSignals(True)
        self.let_twitch.setChecked(not output.enhanced_max_kbps and not output.enhanced_max_tracks)
        self.let_twitch.blockSignals(False)
        self.ignore_label.setText(tr("Ignore {service}'s limits", service=service.label))
        self.hero_logo.setPixmap(platform_logos.tile(output.service or "custom", 28,
                                                     "RT" if (output.service or "custom") == "custom" else service.label[:2],
                                                     ratio=max(2.0, self.devicePixelRatioF())))
        account = self._twitch_account() if is_twitch else None
        self._account_form.setRowVisible(self.use_account_row, is_twitch and account is not None)
        # With the key fetched from the account there is nothing to paste, as in OBS.
        hide_key = is_twitch and account is not None and output.twitch_account
        self.key_row.setVisible(not hide_key)
        self.key_label.setVisible(not hide_key)
        self.paste_button.setVisible((output.service or "") in PASTE_BOTH)
        self.get_key_button.setVisible((output.service or "") in GET_KEY_URLS)
        if self._watch is not None and self._watch["id"] != output.id:
            self._stop_watching("another place was picked")
        can_sign_in = service_signin.available(output.service or "")
        self.signin_row.setVisible(can_sign_in)
        self.signin_label.setVisible(can_sign_in)
        if can_sign_in:  # one sign-in per platform: signed in, the key comes without a new sign-in
            from sprigcast.output import stream_details

            central = stream_details.account(output.service or "")
            gives_key = (output.service or "") in service_signin.GIVES_KEY
            # A key's account outlives a sign-out (the key still works); TikTok's sign-in is the whole story.
            name = central or (output.account if gives_key else "")
            self.signin_state.setText(f"✓&nbsp; <b>{html.escape(_short_name(name))}</b>" if name else "")
            self.signin_state.setToolTip(tr("Signed in as {name}", name=name) if name else "")
            self.signin_state.setStyleSheet(CONNECTED_CHIP if name else "")
            self.signin_state.setVisible(bool(name) and not (central and self.chip_in_head))  # (user 2026-12-02: no "Not signed in" words; the Sign In button says it)
            # (user 01-02 "Yes to all", Petal pick 2: replaces the red of 12-02) Sign In is green on every page, as
            # Twitch's; signed in shows a check and the name in words, so the state is never by colour alone
            # (Petal pick 1) signed in it's Get Key: sky, as everywhere
            self.sign_in_button.setStyleSheet(theme.SMALL_PILL_STYLE + (theme.APPLY_COLORS if central else theme.SAVE_COLORS))
            if not central and not getattr(self, "_said_green", False):
                self._said_green = True
                log.info("place: %s's Sign In is green, as Twitch's", output.service)
            self.sign_out_button.setVisible(bool(central))
            self.reconnect_button.setVisible(bool(central))
            # TikTok shares no key with apps: its sign-in only shows which account is connected.
            self.sign_in_button.setVisible(gives_key or not central)
            self.sign_in_button.setText(tt("Get key") if central else tt("Sign in"))
            self.sign_in_button.setToolTip((tr("Fill in the stream key from your account") if central else (tr("Sign in to fill in the stream key") if gives_key else tr("Sign in to show which account is connected"))))
        if not can_sign_in or output.id != self._error_for:
            self.signin_error.hide()
        if is_twitch:
            # V1: a green dot and the account, or "Not connected"
            # The Connect Account button alone when not connected; a green chip with the account when it is.
            from sprigcast.output import twitch_auth

            expired = bool(account) and twitch_auth.renew_refused()
            if expired:
                self.twitch_label.setText(f"⚠&nbsp; <b>{html.escape(_short_name(account))}</b>&nbsp; "
                                          + html.escape(tr("Sign-in expired")))
                self.twitch_label.setToolTip(tr("Twitch turned down renewing the sign-in for {account}. Press "
                                                "Reconnect to sign in again.", account=account))
            else:
                self.twitch_label.setText(f"✓&nbsp; <b>{html.escape(_short_name(account))}</b>" if account else "")
                self.twitch_label.setToolTip(tr("Connected as {account}", account=account) if account else "")
            self.twitch_label.setStyleSheet(EXPIRED_CHIP if expired else CONNECTED_CHIP if account else "")
            self.twitch_label.setVisible(expired or bool(account) and not self.chip_in_head)
            # (Dew, build 12) green, a thing to do: in red it read as Remove
            self.twitch_button.setText(tt("Sign In"))  # (Petal, build 16: one word for it everywhere)
            self.twitch_button.setToolTip(tr("Not connected"))
            self.twitch_button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
            self.twitch_button.setVisible(not account)
            self.twitch_sign_out.setVisible(bool(account))
            self.twitch_reconnect.setVisible(bool(account))
        # (TikTok's sign-in names the account only: its key is always pasted, so its boxes never fold)
        fills = is_twitch or can_sign_in and (output.service or "") in service_signin.GIVES_KEY
        self._show_fold(output, fills, account if is_twitch else central if fills else "")

    def _show_fold(self, output: Output, signs: bool, signed_in: str) -> None:
        """Server and Stream Key, folded under "Use a Stream Key Instead" for a place you sign in to. Open by itself
        for a key typed while not signed in, a place with no sign-in, or one Fix or Get Key opened on the key.
        Folding only hides: it never clears a key."""
        if not hasattr(self, "key_fold"):
            return
        typed = bool(self.key.text()) and not signed_in
        opened = not signs or typed or output.id in self.key_open_ids
        why = "no sign-in" if not signs else "a typed key" if typed else "opened on the key" if opened else "signed in" \
            if signed_in else "sign in first"
        self._account_form.setRowVisible(self.key_fold, signs)
        self.key_fold.blockSignals(True)
        self.key_fold.setChecked(opened)
        self.key_fold.blockSignals(False)
        self._fold_arrow(opened)
        self._key_section.setVisible(opened)
        if self._fold_said.get(output.id) != opened:
            self._fold_said[output.id] = opened
            log.info("place: %s's Server and Stream Key %s (%s)", output.service, "open" if opened else "folded", why)

    def _fold_arrow(self, opened: bool) -> None:
        from sprigcast.app import icons

        self.key_fold.setIcon(icons.icon("chevron-down" if opened else "chevron-right", theme.LABEL, 14))

    def open_key(self, output_id: str, why: str) -> None:
        """Fix or Get Key brought you here for the key: its boxes open."""
        self.key_open_ids.add(output_id)
        output = self._current()
        if output is not None and output.id == output_id and hasattr(self, "key_fold") and not self.key_fold.isHidden():
            self.key_fold.blockSignals(True)
            self.key_fold.setChecked(True)
            self.key_fold.blockSignals(False)
            self._fold_arrow(True)
            self._key_section.setVisible(True)
            self._fold_said[output_id] = True
            log.info("place: %s's Server and Stream Key open (%s)", output.service, why)

    def _key_folded(self, opened: bool) -> None:
        output = self._current()
        if output is None:
            return
        (self.key_open_ids.add if opened else self.key_open_ids.discard)(output.id)
        self._fold_arrow(opened)
        self._key_section.setVisible(opened)
        self._fold_said[output.id] = opened
        log.info("place: %s's Server and Stream Key %s by hand", output.service, "opened" if opened else "folded")
        self.window().adjustSize() if self.window() is not self else None

    chip_in_head = False  # the place's own window shows whose account it is beside its name (place_dialog)

    def _fit_list(self) -> None:
        """The place list as tall as its cards (so + Add place sits under the last), scrolling once it can't be."""
        rows = sum(self.list.sizeHintForRow(i) for i in range(self.list.count()))
        self.list.setMaximumHeight(max(4, rows + 4))

    def _card_icon(self, output: Output):
        """The place's logo tile (a new place without a service yet: a blank tile)."""
        if output.id in self._unpicked:
            return platform_logos.icon(None, CARD_TILE, "")
        service = output.service or "custom"
        label = SERVICES.get(service, SERVICES["custom"]).label
        return platform_logos.icon(service, CARD_TILE, "RT" if service == "custom" else label[:2])

    def _card_text(self, output: Output) -> str:
        if output.id in self._unpicked:
            return f"{tr(NEW_PLACE)}\n{tr(PICK_SERVICE)}"
        text = place_card_text(output)
        if output.id in self.live_ids:  # sending right now, whatever its switch says for next time
            text = text.removesuffix(tr(" · Off")) + " · Live"
        return text

    def _show_unpicked(self, unpicked: bool) -> None:
        """A new place shows only the service to pick; the rest appears once one is picked."""
        for widget in (self.twitch_row, self.use_account_row, self.signin_row):
            self._account_form.setRowVisible(widget, not unpicked)
        for widget in (self._picture_section, self._key_section, self.enabled, self.enabled_label):
            widget.setVisible(not unpicked)
        extras_on = self.ignore_recommendations.isChecked()
        self._extras_section.setVisible(not unpicked and (self._expert or extras_on))  # never hidden while on
        if unpicked:
            self.enhanced_box.setVisible(False)
            self.bandwidth_test.setVisible(False)
            self.bandwidth_label.setVisible(False)

    def _service_row(self, key: str) -> int:
        """The Service box's row for a place; one from "Show all…" gets a row of its own, above Custom RTMP."""
        row = self.service.findData(key)
        if row < 0 and key in SERVICES:
            row = self.service.findData("custom")
            label = SERVICES[key].label
            self.service.insertItem(row, platform_logos.icon(key, 18, label[:2]), label, key)
        return row if row >= 0 else self.service.findData("custom")

    def _service_picked(self) -> None:
        """The Service box changed: "Show all…" opens the list first (closed without a pick, it goes back)."""
        if self.service.currentData() != ALL_PLACES:
            self._service_was = self.service.currentIndex()
            self._service_changed()
            return
        if self._loading:
            return
        from sprigcast.app.place_picker import pick_place

        was_key = self.service.itemData(self._service_was)
        key = pick_place(self.window())
        self.service.blockSignals(True)
        row = self._service_row(key) if key else self.service.findData(was_key)
        self.service.setCurrentIndex(max(0, row))
        self.service.blockSignals(False)
        self._service_was = self.service.currentIndex()
        if key:
            self._service_changed()

    def _service_changed(self) -> None:
        output = self._current()
        if output is None or self._loading:
            return
        if not self.service.currentData():  # back to "Pick a service": nothing to fill in
            return
        if output.id in self._unpicked:  # first pick: the place comes alive with that service's settings
            self._unpicked.discard(output.id)
            # (Dew, build 18, B3) Custom RTMP with no key started Active and Save turned it off without a word: it
            # starts off and comes on once its key is typed or pasted
            wait = self.service.currentData() == "custom" and not self.key.text().strip()
            output.enabled = not wait
            if wait:
                self._waits_for_key.add(output.id)
                log.info("place %s: Custom RTMP starts off until it has a stream key", output.id)
            self._loading = True
            self.enabled.setChecked(not wait)
            self._loading = False
            self._show_unpicked(False)
        changed = output.service != self.service.currentData()
        output.service = self.service.currentData()
        service = SERVICES[output.service]
        # Apply the platform's preset: canvas, resolution, frame rate and bitrate.
        self._loading = True
        if changed:  # the old service's server means nothing here: its own (fixed) one, or blank to fill in
            output.server = ""
            output.account = ""  # signed in to the old service, not this one
            if self._error_for == output.id:
                self._error_for = ""
            self.server.setText(service.server or service.default_server)
        self.canvas.setCurrentIndex(max(0, self.canvas.findData(service.canvas)))
        canvas = self._canvas()
        size = preset_size(service, canvas)
        self._fill_size_and_fps(None if size == (canvas.width, canvas.height) else size,
                                None if service.fps >= canvas.fps else service.fps)
        self.bitrate.setValue(service.kbps)
        self._loading = False
        self._edited()

    def _canvas_changed(self) -> None:
        if self._loading:
            return
        self._fill_size_and_fps(None, None)
        self._edited()

    def _edited(self) -> None:
        output = self._current()
        if output is None or self._loading or output.id in self._unpicked:
            return
        service = SERVICES.get(self.service.currentData(), SERVICES["custom"])
        if output.id in self._waits_for_key and self.key.text().strip():  # its key is in: Active comes on
            self._waits_for_key.discard(output.id)
            self._loading = True
            self.enabled.setChecked(True)
            self._loading = False
            log.info("place %s: has a stream key now, so it's Active", output.id)
        elif output.id in self._waits_for_key and self.enabled.isChecked():
            self._waits_for_key.discard(output.id)  # turned on by hand: it's theirs from here
        output.enabled = self.enabled.isChecked()
        output.name = self.place_name.text().strip() if (self.service.currentData() or output.service) == "custom" else ""
        output.service = self.service.currentData() or output.service  # "Pick a service" changes nothing
        output.server = "" if service.server else self.server.text().strip()
        output.canvas = self.canvas.currentData()
        size = self.size_box.currentData() or ""
        output.size = tuple(int(n) for n in size.split("x")) if size else None
        output.fps = self.fps.currentData() or None
        output.bitrate_kbps = self.bitrate.value()
        output.audio = self.audio.currentData() or "stream"
        output.bandwidth_test = service.bandwidth_test and self.bandwidth_test.isChecked()
        output.twitch_account = output.service == "twitch" and self.use_account.isChecked()
        was = (output.enhanced, output.enhanced_vertical)
        output.enhanced = output.service == "twitch" and self.enhanced.isChecked()
        from sprigcast.output.enhanced import vertical_allowed

        if vertical_allowed():  # while the row is hidden, a saved choice stays as it was
            # the pick is kept while Enhanced is off (sends_vertical needs both): off, Save, on again showed None
            # (Dew, build 18)
            output.enhanced_vertical = bool(self.extra_canvas.currentData())
        if (output.enhanced, output.enhanced_vertical) != was:  # found off with nothing in the log (PC, 2026-11-22)
            log.info("place %s: Enhanced Broadcasting %s%s", output.id, "on" if output.enhanced else "off",
                     " with the vertical canvas" if output.enhanced and output.enhanced_vertical else "")
        output.enhanced_max_tracks = 0 if self.enhanced_tracks_auto.isChecked() else self.enhanced_tracks.value()
        output.enhanced_max_kbps = 0 if self.enhanced_kbps_auto.isChecked() else self.enhanced_kbps.value()
        output.ignore_recommendations = self.ignore_recommendations.isChecked()
        output.auto_bitrate = self.auto_bitrate.isChecked()
        if not output.key_ref:
            output.key_ref = f"sprigcast/{output.id}"
        self.keys[output.key_ref] = self.key.text().strip()
        self._show_service(output)
        self.list.item(self.list.currentRow()).setText(self._card_text(output))
        self.list.item(self.list.currentRow()).setIcon(self._card_icon(output))
        self.hero.setText(tr(SERVICES.get(output.service or "custom", SERVICES["custom"]).label))

    def _twitch_clicked(self) -> None:
        output = self._current()
        if output is None:
            return
        if twitch_auth.connected_account():  # connected already: Sign out is the button beside it
            self._show_service(output)
            return
        from sprigcast.app.twitch_connect import TwitchConnectDialog

        dialog = TwitchConnectDialog(self)
        if not modal(dialog):
            return
        if dialog.stream_key:
            self.key.setText(dialog.stream_key)  # saved too, so going live still works if Twitch is unreachable
        self._show_service(output)
        self.use_account.setChecked(True)
        self._edited()

    def _twitch_account(self) -> str | None:
        """The connected Twitch login, from settings (instant). Never recorded (older installs, a first run): it's
        looked up in the password store on a worker and the place filled in when that's back. Opening the store
        on the window's thread held the Stream page 16.6 s on a cold build machine (#672's smoke run, 2026-11-19)."""
        login = twitch_auth.remembered_login()
        if login is None:
            self._find_twitch_account()
            return None
        return login or None

    def _find_twitch_account(self) -> None:
        if getattr(self, "_twitch_lookup", None) is not None:
            return  # already looking (or looked: what it found is in settings now)
        from PySide6.QtCore import QTimer

        from sprigcast.core import workers

        self._twitch_lookup = workers.run(lambda: twitch_auth.connected_account() or "", name="twitch-account")
        self._twitch_poll = QTimer(self, interval=50)
        self._twitch_poll.timeout.connect(self._twitch_found)
        self._twitch_poll.start()

    def _twitch_found(self) -> None:
        lookup = self._twitch_lookup
        if not lookup.done():
            return
        self._twitch_poll.stop()
        try:
            login = lookup.result() or ""
        except Exception:  # noqa: BLE001  the store couldn't be read: as if nobody's connected, asked again next time
            return
        twitch_auth._announce(login)  # recorded (here, on the window's thread): instant from now on
        output = self._current()
        if login and output is not None and (output.service or "") == "twitch":
            self._show_service(output)

    def _key_text(self, output: Output) -> str:
        """This place's stream key, read from the password store the first time it's shown."""
        ref = output.key_ref
        if not ref:
            return ""
        if ref not in self.keys:
            value = get_key(ref) or ""
            self.keys[ref] = value
            self._saved_keys.setdefault(ref, value)
        return self.keys[ref]

    def _twitch_reconnect(self) -> None:
        """Twitch's sign-in again over the one there (new permissions, a token gone stale): the new tokens replace
        the old, so places, rewards and settings stay. Signing out is only Sign out's job."""
        output = self._current()
        if output is None:
            return
        from sprigcast.app.twitch_connect import TwitchConnectDialog

        log.info("stream: Twitch reconnect asked for")
        dialog = TwitchConnectDialog(self)
        if not modal(dialog):
            return
        if dialog.stream_key:
            self.key.setText(dialog.stream_key)
        self._show_service(output)
        self._edited()

    def _sign_in_clicked(self, again: bool = False) -> None:
        """YouTube or Kick: fill in the key (and Kick's server). Signed in to the platform already, straight from
        the account; otherwise sign in once, which signs in Stream details and chat too. again (Reconnect): the
        sign-in runs once more over the one there, nothing signed out first."""
        output = self._current()
        if output is None:
            return
        from sprigcast.app.signin_dialog import SignInDialog
        from sprigcast.output import service_signin, stream_details

        vertical = output.service == "youtube" and output.canvas == "vertical"  # its own key for Dual stream
        if not again and stream_details.account(output.service or "") and output.service in service_signin.GIVES_KEY:
            self._key_from_account(output, vertical)
            return
        extra = {"begin": lambda s: service_signin.begin(s, vertical=True), "gives": ("Streaming",)} if vertical else {}
        dialog = SignInDialog(output.service or "", self, **extra)
        try:
            ok = bool(dialog.exec())
            fetched, error = dialog.fetched if ok else None, dialog.error
        finally:
            dialog.deleteLater()
        if fetched is None:
            if error:  # stays on the place, so it's still there once the window has closed
                self._error_for = output.id
                self.signin_error.setText(error)
                self.signin_error.show()
            return
        self._use_fetched(output, fetched)

    def _paste_clicked(self) -> None:
        """The clipboard is read here only, when Paste is pressed; what it held is never logged."""
        from PySide6.QtWidgets import QApplication

        output = self._current()
        if output is None or self.server.isReadOnly() and self.key.isReadOnly():
            return
        server, key = split_paste(QApplication.clipboard().text())
        if not server and not key:
            log.info("place %s: Paste found no server or key to put in", output.id)
            self._say_instead(tr("Copy the Server URL or Stream Key first."))
            return
        what = self._put_in(server, key)
        log.info("place %s: Paste put in the %s", output.id, what)
        self._say_instead(None)

    def _put_in(self, server: str, key: str) -> str:
        """Fill the boxes from a copy; says which were filled: "server", "key" or "server and key"."""
        if server and not self.server.isReadOnly():
            self.server.setText(server)
            self.server.setCursorPosition(0)
        else:
            server = ""
        if key:
            self.key.setText(key)
        self._edited()
        return "server and key" if server and key else "server" if server else "key"

    def _say_instead(self, words: str | None) -> None:
        """words in place of the help line (kept in its "tip" property), or None: its help line back."""
        if words is not None:
            if self.help.property("tip") is None:
                self.help.setProperty("tip", self.help.text())
            self.help.setText(words)
        elif self.help.property("tip") is not None:
            self.help.setText(self.help.property("tip"))
            self.help.setProperty("tip", None)

    def _get_key_clicked(self) -> None:
        """TikTok's page opens in the browser; then, for WATCH_S, each copy of the Server URL or Stream Key fills
        its box. The clipboard is read only while this waits, and only what's copied then; never logged."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QApplication

        output = self._current()
        url = GET_KEY_URLS.get((output.service or "") if output is not None else "")
        if output is None or not url:
            return
        opened = QDesktopServices.openUrl(QUrl(url))
        log.info("place %s: Get Key opened TikTok's page%s; copies fill the boxes for %d minutes", output.id,
                 "" if opened else " (the browser didn't say it opened)", WATCH_S // 60)
        if self._watch is None:
            QApplication.clipboard().dataChanged.connect(self._copied)
        self._watch = {"id": output.id, "left": {"key"} | (set() if self.server.isReadOnly() else {"server"})}
        self._watch_timer.start(WATCH_S * 1000)
        self._say_instead(tr("Press Save & Go LIVE on TikTok's page, then copy the Server URL and Stream Key."))
        # (Petal) the help line keeps one size while its words change, so nothing beside or below it moves
        wide = max(self.help.width(), 1)
        words = (self.help.text(), tr("Now copy the Stream Key."), tr("Now copy the Server URL."),
                 tr("Press Paste to use what you copied."))
        tall = max(self.help.fontMetrics().boundingRect(0, 0, wide, 10_000, Qt.TextFlag.TextWordWrap, w).height()
                   for w in words)
        self.help.setMinimumSize(wide, tall)

    def _copied(self) -> None:
        from PySide6.QtWidgets import QApplication

        watch = self._watch
        output = self._current()
        if watch is None:
            return
        if not self.key.isVisible() or output is None or output.id != watch["id"]:  # (a place pop-up shows the page's boxes, not the page)
            self._stop_watching("the place closed" if not self.key.isVisible() else "another place was picked")
            return
        server, key = split_paste(QApplication.clipboard().text())
        if key and not looks_like_key(output.service or "", key):
            key = ""  # one word that isn't TikTok's key shape: a password, a word from chat, or a key shaped anew
            if not server and "key" in watch["left"]:  # (Petal) Paste, pressed on purpose, takes it if it's the key
                self._say_instead(tr("Press Paste to use what you copied."))
                return
        if not server and not key:
            return  # something else was copied: nothing to say, nothing kept
        what = self._put_in(server, key)
        log.info("place %s: a copy put in the %s", output.id, what)
        watch["left"] -= {"server"} if what == "server" else {"key"} if what == "key" else {"server", "key"}
        if not watch["left"]:
            self._stop_watching("both are in")
            return
        self._say_instead(tr("Now copy the Stream Key.") if "key" in watch["left"]
                          else tr("Now copy the Server URL."))

    def _stop_watching(self, why: str) -> None:
        from PySide6.QtWidgets import QApplication

        if getattr(self, "_watch", None) is None:  # (also a hide while the page is still being made)
            return
        log.info("place %s: copies stopped filling the boxes (%s)", self._watch["id"], why)
        self._watch = None
        self._watch_timer.stop()
        try:
            QApplication.clipboard().dataChanged.disconnect(self._copied)
        except (RuntimeError, TypeError):
            pass
        self._say_instead(None)
        self.help.setMinimumSize(0, 0)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self._stop_watching("the place closed")
        super().hideEvent(event)

    def _current_service(self) -> str:
        output = self._current()
        return (output.service or "") if output is not None else ""

    def _sign_out(self, service: str) -> None:
        """Sign out of the platform everywhere: every place on it, Stream details and chat. Keys already filled in
        keep working. Never done after a place's own sign-in: Google's revoke ends the whole grant (#596/#603)."""
        if not service:
            return
        from sprigcast.app.accounts_page import sign_out

        error = sign_out(service)
        output = self._current()
        if error and output is not None:
            self._error_for = output.id
            self.signin_error.setText(error)
            self.signin_error.show()
        if output is not None:
            self._show_service(output)

    def _use_fetched(self, output: Output, fetched) -> None:
        self._error_for = ""
        self.signin_error.hide()
        output.account = fetched.account
        if fetched.key:  # a TikTok sign-in brings no key: keep the pasted one
            self.key.setText(fetched.key)
        if fetched.server and not self.server.isReadOnly():
            self.server.setText(tr(fetched.server))
        self._edited()

    def _key_from_account(self, output: Output, vertical: bool) -> None:
        """On a worker: the key through the signed-in account. The answer is picked up on the UI thread."""
        import threading

        from sprigcast.output import service_signin

        box: dict = {}

        def work() -> None:  # no Qt in here
            try:
                box["fetched"] = service_signin.key_from_account(output.service or "", vertical)
            except Exception as exc:  # noqa: BLE001 (worded for the person, or a plain note)
                box["error"] = str(exc) if isinstance(exc, service_signin.SignInError) else "Couldn't get the key."
                if not isinstance(exc, service_signin.SignInError):
                    log.warning("sign-in: %s key from the account failed", output.service, exc_info=True)

        self.sign_in_button.setEnabled(False)
        thread = threading.Thread(target=work, name="destination-key", daemon=True)
        thread.start()
        timer = QTimer(self)
        timer.setInterval(100)

        def check() -> None:
            if thread.is_alive():
                return
            timer.stop()
            timer.deleteLater()
            self.sign_in_button.setEnabled(True)
            if self._current() is not output:
                return  # another place is showing now
            if "fetched" in box:
                self._use_fetched(output, box["fetched"])
            else:
                self._error_for = output.id
                self.signin_error.setText(box.get("error", "Couldn't get the key."))
                self.signin_error.show()

        timer.timeout.connect(check)
        timer.start()

    # Result ------------------------------------------------------------------------

    def apply_to(self, collection: SceneCollection) -> bool:
        """Write outputs back and save keys. Returns False (and says why) if a key could not be saved."""
        if self._begun or getattr(self, "_add_when_built", False):  # (never opened: no form to make just to save)
            self.finish()
        try:
            for key_ref, key in self.keys.items():
                if key != self._saved_keys.get(key_ref, ""):
                    set_key(key_ref, key)
                    for output in self.outputs:  # a new key hasn't gone out on a live yet
                        if output.key_ref == key_ref and output.key_used_at:
                            output.key_used_at = 0.0
                            log.info("place %s: a new stream key, not used for a live yet", output.id)
        except Exception as exc:
            msgbox.critical(self, tr("SprigCast"), tr("Could not save the stream key:\n{exc}", exc=exc))
            return False
        others = [o for o in collection.outputs if o.type != "stream"]
        picked = [o for o in self.outputs if o.id not in self._unpicked]  # a place left blank isn't kept
        before = {o.id: o.service for o in collection.outputs if o.type == "stream"}
        after = {o.id: o.service for o in picked}
        for output_id in before.keys() - after.keys():  # one line each, so a log shows where a place went
            log.info("places: %s (%s) removed in Settings", output_id, before[output_id] or "custom")
        for output_id in after.keys() - before.keys():
            log.info("places: %s (%s) added in Settings", output_id, after[output_id] or "custom")
        sending = {o.id: o for o in collection.outputs if o.type == "stream" and o.id in self.live_ids}
        # copies: later edits wait for Apply. A place sending right now stays exactly as it went live.
        collection.outputs = others + [sending.get(o.id, o).model_copy() for o in picked]
        for output in sending.values():  # (and can't be removed from under its stream)
            if all(o.id != output.id for o in collection.outputs):
                collection.outputs.append(output)
        return True


def _reconnect_button() -> QPushButton:
    """Reconnect: an icon button beside Sign out, teal (its own job colour), the refresh arrow in white."""
    from sprigcast.app import icons

    button = QPushButton()
    button.setIcon(icons.icon("pack:refresh", "#ffffff", 16))
    button.setStyleSheet(theme.color_disc(30, RECONNECT_HUE))
    button.setFixedSize(30, 30)
    button.setToolTip(tr("Reconnect: sign in again without signing out (new permissions, an expired sign-in)"))
    button.setAccessibleName(tr("Reconnect"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


RECONNECT_HUE = "#1f9e98"  # teal: reconnecting is its own job (colour sheet, one colour per job)
