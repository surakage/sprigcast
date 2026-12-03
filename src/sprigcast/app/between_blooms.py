"""Between Blooms (Version 1 mockups 20 and 21): transitions for particular switches, like a stinger into BRB.

One pop-up with two pages. The list: one row per switch ([From] → [To], its transition, ›), a search disc and ×
at the top, Add a Switch and Done at the foot. A row opens its page: back, "Into <bloom>", Remove (asks once),
the From and To drop-downs, the Transition pick and a card with that transition's own settings, Done.

Rules are edited in place, as before (the old RulesTable did the same): every change calls `changed()`.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card, icons, theme
from sprigcast.app.card import PRIMARY_PILL, CardDialog
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import ANY, SceneCollection, TransitionRule

LIST_W, PAGE_W = 520, 560  # the mockup's two widths
PILL_MAX = 170  # a bloom's pill on a row: a long name ends in "…"


def _room(widget: QWidget | None) -> int:
    from PySide6.QtGui import QGuiApplication

    screen = (widget.screen() if widget is not None else None) or QGuiApplication.primaryScreen()
    return screen.availableGeometry().width() - 24 if screen is not None else PAGE_W


def bloom_choices(collection: SceneCollection) -> list[tuple[str, str]]:
    """(scene id, name) of every main bloom: shows that are not just another canvas's twin, A-Z."""
    return sorted(((s.id, s.name) for s in collection.scenes if s.kind == "show" and s.linked_to is None),
                  key=lambda pair: pair[1].casefold())


def bloom_name(collection: SceneCollection, scene_id: str) -> str:
    if scene_id == ANY:
        return tt("Any Bloom")
    scene = next((s for s in collection.scenes if s.id == scene_id), None)
    return (scene.name or "?") if scene is not None else tr("Removed")


def kind_tile(kind: str, size: int = 22) -> QPixmap:
    """The small tile before a transition's name: the clip for a stinger, two squares for the rest (mockup)."""
    name, colour = ("clip", "violet") if kind == "stinger" else ("fade", "slate")
    return icons.tile_icon(name, colour, size).pixmap(size, size)


def arrow_pixmap(size: int = 18) -> QPixmap:
    """The mockup's → between the two blooms."""
    ratio = 2.0
    pix = QPixmap(int(size * ratio), int(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(theme.MUTED), size / 24 * 2.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    k = size / 24
    p.drawLine(QPointF(5 * k, 12 * k), QPointF(19 * k, 12 * k))
    p.drawPolyline([QPointF(13 * k, 6 * k), QPointF(19 * k, 12 * k), QPointF(13 * k, 18 * k)])
    p.end()
    return pix


def _arrow() -> QLabel:
    label = QLabel()
    label.setPixmap(arrow_pixmap())
    label.setStyleSheet("background: transparent;")
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return label


def disc(icon: str, tip: str, size: int = 32) -> QPushButton:
    """A round icon button: the raised dark disc with a white icon, the same in Dark and Light."""
    button = QPushButton()
    button.setStyleSheet(theme.disc_style(size))
    button.setFixedSize(size, size)
    if icon == "close":
        theme.make_cross(button, size, red=True)  # (only Close uses it)
    else:
        button.setIcon(icons.icon(icon, theme.DISC_ICON, 16))
        button.setIconSize(QSize(15, 15))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tt(tip))
    button.setAccessibleName(tt(tip))
    return button


def _title(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setPixelSize(22)  # (mockup .ttl)
    font.setWeight(font.Weight.Black)
    label.setFont(font)
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
    return label


PILL = (f"background: {theme.RAISED}; border: 1px solid {theme.EDGE}; border-radius: 10px; padding: 5px 11px;"
        f" color: {theme.TEXT_BRIGHT}; font-weight: 800;")
ROW_STYLE = (
    f"QPushButton#switchRow {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE};"
    " border-radius: 14px; padding: 0; text-align: left; }"
    f"QPushButton#switchRow:hover {{ border-color: {theme.BUTTON_EDGE_HOVER}; }}"
    f"QPushButton#switchRow:focus {{ border-color: {theme.ACCENT}; }}"
)


class SwitchRow(QPushButton):
    """One switch on the list: [From] → [To], its transition's tile and name, ›. A click opens its page."""

    def __init__(self, dialog: "BetweenBloomsDialog", rule: TransitionRule):
        super().__init__()
        from sprigcast.app.transitions_panel import summary

        self.rule = rule
        self.setObjectName("switchRow")
        self.setStyleSheet(ROW_STYLE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(10)
        names = []
        for end in (rule.from_scene, rule.to_scene):
            name = bloom_name(dialog.collection, end)
            names.append(name)
            pill = QLabel()
            pill.setStyleSheet(PILL)
            pill.setText(pill.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, PILL_MAX))
            pill.setToolTip(name)
            pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(pill)
            if len(names) == 1:
                row.addWidget(_arrow())
        row.addStretch(1)
        tile = QLabel()
        tile.setPixmap(kind_tile(rule.transition.kind))
        tile.setStyleSheet("background: transparent;")
        how = QLabel(summary(rule.transition))
        how.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        more = QLabel("›")
        more.setStyleSheet(f"color: {theme.MUTED}; font-size: 18px; font-weight: 900; background: transparent;")
        for widget in (tile, how, more):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(widget)
        row.insertSpacing(row.indexOf(more), 0)
        self.how = how
        self.setAccessibleName(tr("{a} to {b}: {how}", a=names[0], b=names[1], how=how.text()))
        self.setMinimumHeight(row.sizeHint().height())
        self.clicked.connect(lambda: dialog.open_rule(rule))

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = self.layout().minimumSize()
        return QSize(min(hint.width(), 300), hint.height())


class PickButton(QPushButton):
    """A drop-down as the mockup's small button: its words at the left, the chevron at the far end."""

    def __init__(self, stretch: bool = True):
        super().__init__()
        self.setStyleSheet(theme.button_style(12, "0px 12px") + "QPushButton::menu-indicator { image: none; width: 0; }")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(32)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 10, 0)
        row.setSpacing(8)
        self.tile = QLabel()
        self.tile.setStyleSheet("background: transparent;")
        self.words = QLabel()
        self.words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        chevron = QLabel()
        chevron.setPixmap(icons.icon("chevron-down", theme.TEXT, 14).pixmap(14, 14))
        chevron.setStyleSheet("background: transparent;")
        for widget in (self.tile, self.words, chevron):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.tile)
        row.addWidget(self.words, 1 if stretch else 0)
        row.addWidget(chevron)
        self.tile.hide()
        self._stretch = stretch
        self.setSizePolicy(QSizePolicy.Policy.Expanding if stretch else QSizePolicy.Policy.Fixed,
                           QSizePolicy.Policy.Fixed)

    def show_text(self, text: str, tile: QPixmap | None = None) -> None:
        self.tile.setVisible(tile is not None)
        if tile is not None:
            self.tile.setPixmap(tile)
        self._full = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._elide()

    def _elide(self) -> None:
        full = getattr(self, "_full", "")
        if self._stretch:
            room = max(40, self.width() - 12 - 10 - 8 - 14 - 4)
            self.words.setText(self.words.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, room))
        else:
            self.words.setText(full)
            self.setFixedWidth(self.layout().sizeHint().width())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = self.layout().sizeHint()
        return QSize(hint.width(), max(32, hint.height()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(96 if self._stretch else self.sizeHint().width(), 32)


class BetweenBloomsDialog(CardDialog):
    """modal(BetweenBloomsDialog(collection, changed, probe)): the list of switches and each one's page."""

    SEARCH_FROM = 5  # more switches than this: the search field shows open

    def __init__(self, collection: SceneCollection, changed: Callable[[], None],
                 probe: Callable[[str], float | None] | None = None, parent: QWidget | None = None):
        super().__init__("Between Blooms", parent, width=min(PAGE_W, _room(parent)))
        self.collection, self.changed, self.probe = collection, changed, probe
        self.heading.hide()  # each page brings its own heading
        self.rule: TransitionRule | None = None
        self._remove_armed = False
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.body.addWidget(self.stack)
        self.stack.addWidget(self._list_page())
        self.page = QWidget()
        self.stack.addWidget(self.page)
        self.refresh()
        self._set_width(LIST_W)

    # The list ------------------------------------------------------------------------------------------------

    def _list_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("bbPage")
        page.setStyleSheet("#bbPage { background: transparent; }")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_title(tt("Between Blooms")))
        head.addStretch(1)
        self.search_button = disc("search", "Search")
        self.search_button.clicked.connect(self._toggle_search)
        close = disc("close", "Close")
        close.clicked.connect(self.accept)
        head.addWidget(self.search_button)
        head.addWidget(close)
        box.addLayout(head)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tt("Find a Bloom or Transition"))
        self.search.setClearButtonEnabled(True)
        self.search.setStyleSheet(card.FIELD_STYLE)
        self.search.setMinimumHeight(34)
        self.search.textChanged.connect(lambda _text: self.refresh())
        self.search.setVisible(len(self.collection.transition_rules) > self.SEARCH_FROM)
        box.addSpacing(14)
        box.addWidget(self.search)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(8)
        self.rows.setContentsMargins(0, 0, 0, 0)
        box.addLayout(self.rows)
        self.empty = QLabel(tr("No switches yet"))
        self.empty.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent; padding: 8px 2px;")
        box.addWidget(self.empty)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        # Icon only, the green tile alone (user 2026-12-02: saves room); its words are the tooltip
        add = self.add_button = QPushButton()
        add.setIcon(icons.tile_icon("add", theme.TOOL_TILES["add"], 32))
        add.setIconSize(QSize(32, 32))
        add.setFixedSize(36, 36)
        add.setStyleSheet(theme.BARE_ICON_STYLE)
        add.setToolTip(tt("Add a Switch"))
        add.setAccessibleName(tt("Add a Switch"))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add)
        done = QPushButton(tt("Done"))
        done.setStyleSheet(PRIMARY_PILL + "QPushButton { font-size: 14px; padding: 8px 26px; border-radius: 17px; }")
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.clicked.connect(self.accept)
        foot.addWidget(add)
        foot.addStretch(1)
        foot.addWidget(done)
        box.addSpacing(16)
        box.addLayout(foot)
        return page

    def _toggle_search(self) -> None:
        shown = not self.search.isVisible() or bool(self.search.text())
        if self.search.text():
            self.search.clear()
        self.search.setVisible(shown)
        if shown:
            self.search.setFocus()

    def _matches(self, rule: TransitionRule, words: list[str]) -> bool:
        import os

        from sprigcast.app.transitions_panel import summary

        text = " ".join((bloom_name(self.collection, rule.from_scene), bloom_name(self.collection, rule.to_scene),
                         summary(rule.transition), os.path.basename(rule.transition.stinger.path))).casefold()
        return all(word in text for word in words)

    def shown_rules(self) -> list[TransitionRule]:
        """The switches on the list, in order: by the bloom they go to (A-Z), and within
        that by the bloom they come from (Any Bloom first). A bloom going anywhere comes last, as the mockup lists it. A search keeps the ones that match every word."""
        words = self.search.text().casefold().split()

        def order(scene_id: str) -> tuple:
            return (scene_id == ANY, bloom_name(self.collection, scene_id).casefold())

        rules = [r for r in self.collection.transition_rules if self._matches(r, words)]
        return sorted(rules, key=lambda r: (order(r.to_scene), r.from_scene != ANY,
                                            bloom_name(self.collection, r.from_scene).casefold()))

    def row_widgets(self) -> list[SwitchRow]:
        return [w for i in range(self.rows.count()) if isinstance(w := self.rows.itemAt(i).widget(), SwitchRow)]

    def refresh(self) -> None:
        """Rebuild the list (after a switch was added, removed or changed, or a search)."""
        while self.rows.count():
            widget = self.rows.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        shown = self.shown_rules()
        for rule in shown:
            self.rows.addWidget(SwitchRow(self, rule))
        rules = self.collection.transition_rules
        self.empty.setText(tr("No switches yet") if not rules else tr("None match"))
        self.empty.setVisible(not shown)

    def add(self) -> None:
        """A new switch: a copy of the usual transition, from any bloom into the first bloom (A-Z) with no switch
        of its own yet. Its page opens."""
        usual = self.collection.transition
        blooms = bloom_choices(self.collection)
        ruled = {r.to_scene for r in self.collection.transition_rules if r.from_scene == ANY}
        to = next((sid for sid, _name in blooms if sid not in ruled), blooms[0][0] if blooms else ANY)
        rule = TransitionRule(from_scene=ANY, to_scene=to, transition=usual.model_copy(deep=True))
        self.collection.transition_rules.append(rule)
        self.changed()
        self.refresh()
        self.open_rule(rule)

    def remove(self, rule: TransitionRule) -> None:
        self.collection.transition_rules = [r for r in self.collection.transition_rules if r is not rule]
        self.changed()
        self.back()

    # A switch's page ---------------------------------------------------------------------------------------

    def open_rule(self, rule: TransitionRule) -> None:
        from sprigcast.app.transitions_panel import KINDS, MENU_STYLE, TransitionsPanel

        self.rule = rule
        self._remove_armed = False
        old = self.page
        self.page = QWidget()
        self.page.setObjectName("bbPage")
        self.page.setStyleSheet("#bbPage { background: transparent; }")
        box = QVBoxLayout(self.page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(10)
        back = disc("chevron-left", "Back")
        back.clicked.connect(self.back)
        head.addWidget(back)
        self.page_title = _title("")
        self.page_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.page_title, 1)
        self.remove_button = QPushButton(tt("Remove"))
        # (user 2026-12-02) Remove pops in both modes: a raised red pill with white words
        self.remove_button.setStyleSheet(
            "QPushButton { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #e65157, stop:1 #c4323a);"
            " color: #ffffff; border: 1px solid #9c2229; border-radius: 15px; padding: 5px 16px;"
            " min-height: 20px; font-weight: 800; }"
            "QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ee6268, stop:1 #d03b43); }"
            "QPushButton:pressed { background: #b02a31; }")
        self.remove_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_button.clicked.connect(self._remove_clicked)
        head.addWidget(self.remove_button)
        box.addLayout(head)

        ends = QHBoxLayout()
        ends.setSpacing(8)
        self.from_pick, self.to_pick = PickButton(), PickButton()
        for pick, end in ((self.from_pick, "from_scene"), (self.to_pick, "to_scene")):
            menu = QMenu(pick)
            menu.setStyleSheet(MENU_STYLE)
            menu.aboutToShow.connect(lambda m=menu, e=end, b=pick: self._fill_ends(m, e, b))
            pick.setMenu(menu)
        self.from_pick.setToolTip(tr("Coming from this bloom"))
        ends.addWidget(self.from_pick, 1)
        ends.addWidget(_arrow())
        ends.addWidget(self.to_pick, 1)
        box.addSpacing(16)
        box.addLayout(ends)

        kind_row = QHBoxLayout()
        kind_row.setSpacing(12)
        kind_row.addWidget(card.field_label("Transition"))
        kind_row.addStretch(1)
        self.kind_pick = PickButton(stretch=False)
        kinds = QMenu(self.kind_pick)
        kinds.setStyleSheet(MENU_STYLE)
        self._kind_actions = {}
        for kind, label, tip in KINDS:
            action = kinds.addAction(tt(label), lambda k=kind: self._set_kind(k))
            action.setToolTip(tr(tip))
            action.setCheckable(True)
            self._kind_actions[kind] = action
        kinds.aboutToShow.connect(
            lambda: [a.setChecked(k == self.rule.transition.kind) for k, a in self._kind_actions.items()])
        self.kind_pick.setMenu(kinds)
        kind_row.addWidget(self.kind_pick)
        box.addSpacing(10)
        box.addLayout(kind_row)

        # The picked transition's own settings, on a card (the transition pop-up's rows, without its picture
        # and the nine choices: the Transition pick above stands for them).
        self.settings_card, inner = card.section("", spacing=0)
        inner.setContentsMargins(14, 4, 14, 14)
        self.panel = TransitionsPanel(rule.transition, self._edited, self.probe, pop=True, bare=True)
        inner.addWidget(self.panel)
        box.addSpacing(14)
        box.addWidget(self.settings_card)

        foot = QHBoxLayout()
        foot.addStretch(1)
        done = QPushButton(tt("Done"))
        done.setStyleSheet(PRIMARY_PILL + "QPushButton { font-size: 14px; padding: 8px 26px; border-radius: 17px; }")
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.clicked.connect(self.back)
        foot.addWidget(done)
        box.addSpacing(18)
        box.addLayout(foot)

        self.stack.insertWidget(1, self.page)
        if old is not None:
            self.stack.removeWidget(old)
            old.deleteLater()
        self.stack.setCurrentWidget(self.page)
        self._set_width(PAGE_W)
        self._show_rule()

    def _fill_ends(self, menu: QMenu, end: str, button: QPushButton) -> None:
        menu.clear()
        menu.setMinimumWidth(button.width())
        current = getattr(self.rule, end)
        for scene_id, name in [(ANY, tt("Any Bloom")), *bloom_choices(self.collection)]:
            action = menu.addAction(name, lambda sid=scene_id: self._set_end(end, sid))
            action.setCheckable(True)
            action.setChecked(scene_id == current)

    def _set_end(self, end: str, scene_id: str) -> None:
        setattr(self.rule, end, scene_id)
        self._show_rule()
        self.changed()

    def _set_kind(self, kind: str) -> None:
        self.panel.set_kind(kind)  # calls _edited
        self._show_rule()

    def _edited(self) -> None:
        self._show_rule()
        self.changed()

    def _show_rule(self) -> None:
        rule = self.rule
        if rule is None:
            return
        from sprigcast.app.transitions_panel import KINDS

        to = bloom_name(self.collection, rule.to_scene)
        self.page_title.setText(tt("Into {name}", name=to))
        self.page_title.setToolTip(self.page_title.text())
        self.from_pick.show_text(bloom_name(self.collection, rule.from_scene))
        self.to_pick.show_text(to)
        label = dict((k, name) for k, name, _tip in KINDS)[rule.transition.kind]
        self.kind_pick.show_text(tt(label), kind_tile(rule.transition.kind, 20))
        self.settings_card.setVisible(self.panel.has_rows())

    def _remove_clicked(self) -> None:
        if not self._remove_armed:  # asks once
            self._remove_armed = True
            self.remove_button.setText(tt("Remove?"))
            return
        self.remove(self.rule)

    def back(self) -> None:
        self.rule = None
        self.refresh()
        self.stack.setCurrentIndex(0)
        self._set_width(LIST_W)

    # Size ----------------------------------------------------------------------------------------------------

    def _set_width(self, width: int) -> None:
        """The card as wide as the mockup's for this page, or the screen's free width when that's less."""
        self._card.setFixedWidth(min(width, _room(self)) - 40)
        page = self.stack.currentWidget()
        for i in range(self.stack.count()):  # only the page on show counts toward the card's height
            other = self.stack.widget(i)
            other.setSizePolicy(QSizePolicy.Policy.Preferred,
                                QSizePolicy.Policy.Preferred if other is page else QSizePolicy.Policy.Ignored)
        self.stack.adjustSize()
        if self.isVisible():
            QTimer.singleShot(0, self, lambda: card.fit_width(self._scroll))
