"""A place's own pop-up over Live (Version 1 mockup "placePop"): the gear on a Destinations row opens it.

It is Settings › Going Live › Destinations's form for that one place (StreamPage, so every row, rule and save is the same), laid out
as the mockup draws it: the logo, the name with a ▾ to switch places, Active and Twitch's Test only;
Connection (and Twitch's Enhanced Broadcasting) on the left, Picture on the right; Remove, Cancel and Save at the foot.
Twitch, YouTube and Kick have two pages (0.7): Details (title, category, tags: Stream Details' own fields, read only
when that page is opened) and Stream, everything above. One Save keeps both; Details only sends what was changed.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import PILL_SHAPE, PRIMARY_PILL, CardDialog
from sprigcast.app.stream_dialog import PAGE_STYLE, Segment, StreamPage, _short_name
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

EXPERT = "settings/expert"  # (settings_window.EXPERT: the same Expert settings switch)
WIDE = 1040  # every place and both pages, so switching never changes the window's width
SERVER_LEAST = 220
LABEL_W, FIELD_W, CANVAS_W, EXTRA_W = 96, 120, 232, 206  # the mockup's label column, number boxes and canvas switch


# (0.8 flat) whose account it is: a quiet outline chip, its words green (amber when Twitch turned down renewing it)
QUIET_CHIP = ("QLabel#placeChip {{ background: transparent; color: {ink}; border: 1px solid {ink};"
              " border-radius: 15px; padding: 4px 13px; font-weight: 800; }}")


def _room() -> int:
    """How wide the card may be: the screen's free width, less a little."""
    screen = QGuiApplication.primaryScreen()
    return screen.availableGeometry().width() - 24 if screen is not None else WIDE


class PlaceDialog(CardDialog):
    """modal(PlaceDialog(collection, output_id)); accepted means saved into the collection (apply_to)."""

    def __init__(self, collection: SceneCollection, output_id: str | None, parent: QWidget | None = None,
                 live_ids=(), other_paths_ids=(), tab: str | None = None, places: StreamPage | None = None):
        """places: Settings' own list, its unsaved switches, order and new place included. tab: "details" or "stream"; None opens Details when you're signed in there and the place is ready."""
        width = max(640, min(WIDE, _room()))
        super().__init__("Place", parent, width=width)
        self.collection = collection
        self.heading.hide()  # the place's own logo and name head the card
        page = self.page = StreamPage(collection, parent=self)
        page.chip_in_head = True
        page.hide()  # its list of places stays behind (the ▾ switches places); only the form is shown
        page.other_paths_ids = set(other_paths_ids)
        if places is not None:
            page.outputs = [o.model_copy() for o in places.outputs]
            page._list_again()
        if live_ids:
            page.set_live(live_ids)
        page.set_expert(bool(QSettings().value(EXPERT, False, bool)))
        if output_id:
            page.select_output(output_id)

        form = page.form_widget
        scroll = form.parentWidget()
        while scroll is not None and not hasattr(scroll, "takeWidget"):
            scroll = scroll.parentWidget()
        if scroll is not None:
            scroll.takeWidget()  # the card scrolls as a whole, when the screen is small
        groups = form.layout()
        groups.setContentsMargins(0, 0, 0, 0)

        # The heading: logo, name, ▾ | Active, Test only
        hero = groups.itemAt(0).layout()
        hero.setStretchFactor(page.hero, 0)
        self.switch = QPushButton("")
        self.switch.setIcon(icons.icon("chevron-down", theme.MUTED, 16))
        self.switch.setFixedSize(26, 26)
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.setToolTip(tr("Another place"))
        self.switch.setAccessibleName(tr("Another place"))
        self.switch.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                                  f" font-size: 15px; padding: 0; }} QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
        self.switch.clicked.connect(self._places_menu)
        hero.insertWidget(hero.indexOf(page.hero) + 1, self.switch)
        hero.insertSpacing(hero.indexOf(self.switch) + 1, 18)
        page.enabled_label.setText(tt("Active"))  # (v1-plan: the pop-up's Go live here is "Active")
        page.enabled_label.setWordWrap(False)
        self.account = QLabel()  # whose channel this is, on both pages
        self.account.setObjectName("placeChip")  # (Petal) its own rule, so the card's square labels don't win
        self.account.hide()
        hero.insertWidget(hero.indexOf(self.switch) + 1, self.account)
        hero.addStretch(1)

        # Two columns: Connection and Enhanced Broadcasting | Picture
        at = groups.indexOf(page._connection)
        for card in (page._connection, page.enhanced_box, page.video_box):
            groups.removeWidget(card)
        self.stream_page = QWidget()
        self.stream_page.setObjectName("placeStream")
        columns = self._columns = QHBoxLayout(self.stream_page)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(14)
        left, right = self._left, self._right = QVBoxLayout(), QVBoxLayout()
        for column, cards in ((left, (page._connection, page.enhanced_box)), (right, (page.video_box,))):
            column.setSpacing(14)
            for card in cards:
                column.addWidget(card, 1 if card is cards[-1] else 0)  # both columns end level
                for i in range(card.layout().count(), 1, -1):  # the shorter card's parts share its spare height
                    card.layout().insertStretch(i, 1)
            columns.addLayout(column, 1)  # two even columns, as the mockup
        self.tabs = Segment([("details", tt("Details")), ("stream", tt("Stream"))], self.show_tab)
        self.details_page = QWidget()
        self.details_page.setObjectName("placeDetails")
        self._panes_box = QVBoxLayout(self.details_page)
        self._panes_box.setContentsMargins(0, 0, 0, 0)
        for i, widget in enumerate((self.tabs, self.details_page, self.stream_page)):
            groups.insertWidget(at + i, widget)
        form.setStyleSheet(PAGE_STYLE)  # (once everything has its place: each part is styled once)
        self._as_mockup(page, hero)

        # The foot: Remove (asks once) and Save
        foot = next(groups.itemAt(i).layout() for i in range(groups.count())
                    if groups.itemAt(i).layout() is not None and groups.itemAt(i).layout().indexOf(page.remove_button) >= 0)
        page.remove_button.clicked.disconnect()
        page.remove_button.clicked.connect(self._remove)
        self.save_button = QPushButton(tt("Save"))
        self.save_button.setStyleSheet(PRIMARY_PILL + "QPushButton { font-size: 15px; font-weight: 800;"
                                       " padding: 9px 30px; border-radius: 19px; }" + theme.SAVE_COLORS)  # the mockup's big Save
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setDefault(True)
        self.save_button.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        self.save_button.clicked.connect(self._save)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        foot.takeAt(foot.count() - 1)  # (the note is the stretch now)
        foot.setSpacing(14)
        foot.addWidget(self.note, 1)
        cancel = self.cancel_button = QPushButton(tt("Cancel"))  # (Dew, build 12) as every window with a Save, no ×
        cancel.setStyleSheet(PRIMARY_PILL + "QPushButton { font-size: 15px; font-weight: 800;"
                             " padding: 9px 30px; border-radius: 19px; }" + theme.CANCEL_COLORS)
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        foot.addWidget(self.save_button)
        last = groups.itemAt(groups.count() - 1)
        if last is not None and last.spacerItem() is not None:  # no stretch under the foot: just as tall as needed
            groups.takeAt(groups.count() - 1)
        self.body.setContentsMargins(20, 6, 16, 6)  # (a little more room for the two columns)
        self.body.addWidget(form)
        page.server.textChanged.connect(page.server.setToolTip)  # a long address whole
        page.server.setToolTip(page.server.text())
        self.removed = False
        self.jobs = None  # Details' web calls (stream_details_dialog.Jobs), made with its first page
        self.panes: dict = {}
        self.tab = "stream"
        self._saving = self._kept = False
        self._flat_look(hero, foot)
        self.show_tab(tab or self._first_tab())
        # (user 2026-12-10: signing in to YouTube clipped Picture and Save) the form changes after it opens (the
        # account chip, Sign Out, a sign-in error): fit the card again whenever its rows ask for new room
        self._refit = QTimer(self, singleShot=True, interval=0)
        self._refit.timeout.connect(self._fit)
        form.installEventFilter(self)

    def _as_mockup(self, page: StreamPage, hero) -> None:
        """The cards as the V1 mockup draws them (placePop), in the app's own card, field and switch styles:
        titles without the leaf, labels on the left in a short column, the account line across the card, no
        helper lines; no Service picker (a place's service is set when it's added)."""
        form = page.form_widget
        for leaf in form.findChildren(QLabel, "streamLeaf"):
            leaf.setParent(page._spare)
        for card in (page._connection, page.enhanced_box, page.video_box):
            head = card.layout().itemAt(0).layout()
            if head is not None:
                head.setContentsMargins(20, 16, 20, 0)
        for layout in form.findChildren(QFormLayout):
            layout.setContentsMargins(20, 0, 20, 0)
            layout.setHorizontalSpacing(12)
            layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for label in form.findChildren(QLabel, "streamLabel"):
            # (user 2026-12-02: darker in Light) the full text colour, a little bolder
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            label.setFixedWidth(LABEL_W)
            label.setWordWrap(label.sizeHint().width() > LABEL_W)
        for layout in form.findChildren(QFormLayout):  # each label level with the middle of its field
            for row in range(layout.rowCount()):
                label = layout.itemAt(row, QFormLayout.ItemRole.LabelRole)
                field = layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if label is not None and label.widget() is not None and field is not None:
                    label.widget().setMinimumHeight(field.sizeHint().height())
        page.canvas_seg.setFixedWidth(CANVAS_W)  # the two halves even, as wide as the mockup's
        for button in page.canvas_seg.buttons.values():
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # Left out, as in the mockup: the Service row and the helper lines.
        # (A place with no sign-in keeps where to find its key: its Connection card has the room.)
        for widget in (page.service, page.limits, page.video_note, page.enhanced_intro,
                       page.enhanced_note):
            self._leave_out(widget)
        # Fields as wide as the mockup's, not stretched across the card.
        for spin in (page.bitrate, page.enhanced_kbps):
            spin.setMinimumWidth(0)
            spin.setFixedWidth(FIELD_W)
        for row in (page.size_box.parentWidget(), page.enhanced_kbps.parentWidget()):
            box = row.layout()
            for i in range(box.count()):
                box.setStretch(i, 0)
            box.addStretch(1)
        page.extra_canvas.setFixedWidth(EXTRA_W)  # as long as the mockup's, not across the card
        # Size, frame rate and bitrate just as wide as what they hold, a small gap before the chevron (user
        # 2026-12-02: "60 fps is taking up too much space").
        from PySide6.QtGui import QFont, QFontMetrics

        heavy = QFont(page.size_box.font())
        heavy.setWeight(QFont.Weight.Bold)  # (measured a little heavy: the field's own weight never clips)
        bold = QFontMetrics(heavy)
        for combo in (page.size_box, page.fps):
            texts = [combo.itemText(i) for i in range(combo.count())] + [combo.currentText(), "1920×1080"
                     if combo is page.size_box else "60"]
            widest = max(bold.horizontalAdvance(t) for t in texts)
            combo.setMinimumWidth(0)
            combo.setFixedWidth(widest + 70)  # its padding, the chevron and a small gap
        for spin in (page.bitrate, page.enhanced_kbps):
            spin.setFixedWidth(bold.horizontalAdvance("50,000 kbps") + 34)
        # The words in the fields and the canvas switch: the full text colour too
        # Each field's own sheet, not the whole card's: a new sheet on the card restyled every widget in it again,
        # 334-388 ms of the open on the Mac (Maple, build 9, place_dialog.py:190)
        for kind in (QLineEdit, QComboBox, QAbstractSpinBox):  # (only its own kind: a QLineEdit rule on a spin box
            for field in form.findChildren(kind):              # reached its inner box and pushed it out)
                if kind is QLineEdit and isinstance(field.parentWidget(), (QComboBox, QAbstractSpinBox)):
                    continue
                field.setStyleSheet(field.styleSheet() + f" {kind.__name__} {{ color: {theme.TEXT_BRIGHT}; }}")
        for card in (page._connection, page.enhanced_box, page.video_box):  # titles as the mockup: 17 px, heavy
            head = card.layout().itemAt(0).layout()
            for i in range(head.count() if head is not None else 0):
                title = head.itemAt(i).widget()
                if isinstance(title, QLabel) and title.text():
                    font = title.font()
                    font.setPixelSize(17)
                    font.setWeight(font.Weight.ExtraBold)
                    title.setFont(font)
        page.remove_button.setStyleSheet(theme.REMOVE_PILL + PILL_SHAPE)  # (user 2026-12-02) a red pill, Save's size
        # The heading's words, as the mockup: bright and bold, the name a little smaller.
        for label in (page.enabled_label, page.bandwidth_label):
            label.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; font-size: 14px; background: transparent;")
        font = page.hero.font()
        font.setPixelSize(20)
        font.setWeight(font.Weight.Black)
        page.hero.setFont(font)

    def _flat_look(self, hero, foot) -> None:
        """(0.8 flat, Petal pc-08 dest.js) a head bar (logo, name, account chip, Active, Test Only, Close) over a
        hairline, the tab row over another, Connection | Picture split by one line, each a tinted title bar over
        flat rows on hairlines, and a foot bar (Remove, the hint, Save) over its hairline. No card in a card."""
        page = self.page
        form = page.form_widget
        groups = form.layout()
        self.flat_shell(None)
        line = self._head.layout()
        groups.removeItem(hero)
        hero.setParent(None)
        line.addLayout(hero, 1)
        self._hero = hero
        groups.setSpacing(0)
        page.live_note.setContentsMargins(24, 10, 20, 0)
        # The tab row over its hairline
        at = groups.indexOf(self.tabs)
        groups.removeWidget(self.tabs)
        bar = self._tab_bar = QWidget()
        bar.setObjectName("placeTabs")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setStyleSheet(f"#placeTabs {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}")
        row = QHBoxLayout(bar)
        row.setContentsMargins(24, 12, 20, 12)
        row.addWidget(self.tabs)
        row.addStretch(1)
        groups.insertWidget(at, bar)
        self._panes_box.setContentsMargins(0, 0, 0, 0)
        # Flat columns: no cards, no stretch between their rows (both columns start level and keep no gaps)
        self._columns.setSpacing(0)
        for column in (self._left, self._right):
            column.setSpacing(0)
            for card in (page._connection, page.enhanced_box, page.video_box):
                if column.indexOf(card) >= 0:
                    column.setStretchFactor(card, 0)
            column.addStretch(1)
        for card in (page._connection, page.enhanced_box, page.video_box):
            outer = card.layout()
            for i in range(outer.count() - 1, -1, -1):
                item = outer.itemAt(i)
                if item.spacerItem() is not None:
                    outer.takeAt(i)
            outer.setContentsMargins(0, 0, 0, 12)
            outer.setSpacing(0)
            head = outer.itemAt(0).layout()
            if head is not None:
                head.setContentsMargins(24, 12, 20, 0)
            for layout in card.findChildren(QFormLayout):
                layout.setContentsMargins(24, 0, 20, 0)
                layout.setVerticalSpacing(17)
            first = outer.itemAt(1).layout() if outer.count() > 1 else None
            if isinstance(first, QFormLayout):
                first.setContentsMargins(24, 13 + 12, 20, 0)  # under the title bar (13 below the title) and its gap
            card.installEventFilter(self)
            card.setProperty("flatPlace", True)
        self.stream_page.installEventFilter(self)
        page._key_form.setContentsMargins(24, 17, 20, 0)
        # (Petal 410) every row in a group the same height: a switch row as tall as a field row
        tall = page.server.sizeHint().height()
        for row in (page.use_account_row, page.twitch_row, page.signin_row, page.key_fold):
            row.setMinimumHeight(tall)
        # the key's dots at the text's size (U+2022, not the big U+25CF)
        page.key.setStyleSheet(page.key.styleSheet() + " QLineEdit { lineedit-password-character: 8226; }")
        form.setStyleSheet(form.styleSheet() + "#streamCard { background: transparent; border: none; border-radius: 0px; }")
        # The account is a row of its own: "Account", the name, then refresh and Sign Out
        self._account_names = []
        for box in (page.twitch_row.box, page.signin_row.layout()):
            label = QLabel(tt("Account"))
            label.setObjectName("streamLabel")
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
            label.setFixedWidth(LABEL_W)
            name = QLabel()
            name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            box.insertWidget(0, label)
            box.insertWidget(1, name)
            self._account_names.append(name)
        # The foot bar under the scrolling part, over its hairline
        groups.removeItem(foot)
        foot.setParent(None)
        foot.setContentsMargins(24, 12, 20, 14)
        bottom = self._foot = QWidget()
        bottom.setObjectName("popCardButtons")
        bottom.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bottom.setStyleSheet(f"#popCardButtons {{ background: transparent; border: none; border-top: 1px solid {theme.PANE_LINE}; }}")
        bottom.setLayout(foot)
        self._card.layout().addWidget(bottom)
        self._scroll.below.append((bottom, 0))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)

    def _flatten_pane(self, pane) -> None:
        """Details as flat as Stream: its section cards become columns with a tinted title bar over rows on
        hairlines, split by one line; the signed-out line is a flat row."""
        from sprigcast.app.card import SECTION_NAME

        pane.layout().setSpacing(0)
        outer = pane.form.layout()
        outer.setSpacing(0)
        side = outer.itemAt(0).layout() if outer.count() else None
        if side is not None:
            side.setSpacing(0)
        for note in (pane.waiting_note, getattr(pane, "dual_note", None)):
            if note is not None:
                note.setContentsMargins(24, 8, 20, 8)
        for frame in pane.findChildren(QWidget, SECTION_NAME):
            frame.setStyleSheet(f"#{SECTION_NAME} {{ background: transparent; border: none; border-radius: 0px; }}")
            box = frame.layout()
            titled = box.count() and isinstance(box.itemAt(0).widget(), QLabel) and box.itemAt(0).widget().objectName() == "sectionTitle"
            box.setContentsMargins(24, 12 if titled else 16, 20, 14 if titled else 16)
            box.setSpacing(17)
            if titled:
                box.insertSpacing(1, 8)  # the title bar's bottom 13 px below the title, then the rows
            frame.setProperty("flatSection", bool(titled))
            frame.installEventFilter(self)

    def _paint_section(self, frame: QWidget) -> None:
        from PySide6.QtGui import QColor, QPainter

        painter = QPainter(frame)
        line = QColor(theme.PANE_LINE)
        box = frame.layout()
        title = box.itemAt(0).widget()
        band = title.geometry().bottom() + 13
        painter.fillRect(0, 0, frame.width(), band, QColor(theme.PANE_TITLE))
        painter.fillRect(0, band, frame.width(), 1, line)
        if frame.x() > 0:
            painter.fillRect(0, 0, 1, frame.height(), line)
        rows = []
        for i in range(2, box.count()):
            item = box.itemAt(i)
            if item.spacerItem() is not None or item.geometry().height() <= 0:
                continue
            if item.widget() is not None and not item.widget().isVisible():
                continue
            g = item.geometry()
            rows.append((g.top(), g.bottom()))
        for (_, end), (start, _) in zip(rows, rows[1:]):
            painter.fillRect(24, (end + start) // 2, frame.width() - 44, 1, line)
        painter.end()

    def _paint_flat(self, widget: QWidget) -> None:
        """A flat column's tinted title bar and the hairlines between its rows; the line between the columns."""
        from PySide6.QtGui import QColor, QPainter

        painter = QPainter(widget)
        line = QColor(theme.PANE_LINE)
        if widget is self.stream_page:  # the line between the columns, below the cards too
            right = self.page.video_box
            if self._right.indexOf(right) >= 0 and right.isVisible():
                painter.fillRect(right.x(), 0, 1, widget.height(), line)
            return
        head = widget.layout().itemAt(0).layout()
        band = head.geometry().bottom() + 13 if head is not None else 0
        painter.fillRect(0, 0, widget.width(), band, QColor(theme.PANE_TITLE))
        painter.fillRect(0, band, widget.width(), 1, line)
        if widget.y() > 0:
            painter.fillRect(0, 0, widget.width(), 1, line)
        if widget.x() > 0:  # (Petal 410) the right column's divider runs through its title bar, as on Details
            painter.fillRect(0, 0, 1, widget.height(), line)
        rows = []
        for layout in widget.findChildren(QFormLayout):
            owner = layout.parentWidget()
            if owner is None or not owner.isVisible():
                continue
            for r in range(layout.rowCount()):
                top = bottom = None
                field = layout.itemAt(r, QFormLayout.ItemRole.FieldRole) or layout.itemAt(r, QFormLayout.ItemRole.SpanningRole)
                if field is None or (field.widget() is not None and not field.widget().isVisible()):
                    continue  # (a hidden field's empty "" label is no row)
                for role in (QFormLayout.ItemRole.LabelRole, QFormLayout.ItemRole.FieldRole, QFormLayout.ItemRole.SpanningRole):
                    item = layout.itemAt(r, role)
                    shown = item is not None and (item.widget() is None or item.widget().isVisible())
                    if not shown or item.geometry().height() <= 0:
                        continue
                    g = item.geometry()
                    y0 = owner.mapTo(widget, g.topLeft()).y() if owner is not widget else g.top()
                    top = y0 if top is None else min(top, y0)
                    bottom = y0 + g.height() if bottom is None else max(bottom, y0 + g.height())
                if top is not None:
                    rows.append((top, bottom))
        rows.sort()
        for (_, end), (start, _) in zip(rows, rows[1:]):
            y = (end + start) // 2
            painter.fillRect(24, y, widget.width() - 44, 1, line)
        painter.end()

    def _leave_out(self, widget: QWidget) -> None:
        """Take a row out of its form and keep it, never shown (the page's code still reads and sets it)."""
        for layout in self.page.form_widget.findChildren(QFormLayout):
            if layout.indexOf(widget) >= 0:
                row = layout.takeRow(widget)
                for item in (row.labelItem, row.fieldItem):
                    if item is not None and item.widget() is not None:
                        item.widget().setParent(self.page._spare)
                return

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.Paint and (watched is getattr(self, "stream_page", None)
                                                   or watched.property("flatPlace")):
            self._paint_flat(watched)
            return False
        if event.type() == QEvent.Type.Paint and watched.property("flatSection"):
            self._paint_section(watched)
            return False
        if event.type() == QEvent.Type.LayoutRequest and self.isVisible():
            self._refit.start()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        QTimer.singleShot(0, self, self._fit)  # once its rows are filled in and its fonts and styles are in place

    def _key_gap(self) -> None:
        """(Petal 410) Server is Connection's first row when the place has no account rows (TikTok, Custom): no
        gap above it then, so it sits level with Canvas beside it."""
        page = self.page
        form = page._account_form
        above = any(form.itemAt(r, role) is not None and form.itemAt(r, role).widget() is not None
                    and not form.itemAt(r, role).widget().isHidden()
                    for r in range(form.rowCount())
                    for role in (QFormLayout.ItemRole.FieldRole, QFormLayout.ItemRole.SpanningRole))
        page._key_form.setContentsMargins(24, 17 if above else 0, 20, 0)

    def _fit(self) -> None:
        """Wider than the mockup when a language needs it (French, Spanish), up to the screen; on a small screen
        (1024 wide) size and frame rate shorten ("1920×1080 (can…") rather than the card running off the edge."""
        self._show_account()  # (signed in or out just now)
        if getattr(self, "_account_names", None) is not None:
            self._key_gap()
        page = self.page  # rows start at the top; the account's line, when there is one, shares the spare height
        page._connection.layout().setStretch(2, 0 if page.signin_row.isHidden() and page.twitch_row.isHidden() else 1)
        most = _room()
        form = self.page.form_widget
        need = lambda: form.minimumSizeHint().width() + 36 + 6 + 12 + 40  # body, holder, scroll bar, shadow
        if most < WIDE or need() > most:
            for combo, letters in ((self.page.size_box, 9), (self.page.fps, 6)):
                if combo.minimumWidth() == combo.property("shortened"):
                    continue  # (done: doing it again asks for another fit, and that one for the next, without end)
                combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                combo.setMinimumContentsLength(letters)
                combo.setMinimumWidth(0)  # (card.fit_width pinned the 12-letter minimum: the shorter one instead)
                combo.setMinimumWidth(min(combo.minimumSizeHint().width(), combo.sizeHint().width()))  # (Qt keeps the old hint)
                combo.setProperty("shortened", combo.minimumWidth())
            form.layout().activate()
        two = self._right.indexOf(self.page.video_box) >= 0
        goal = min(WIDE, most)
        if two and need() > goal:  # a shorter server box keeps two columns, and every place the same width
            was = self.page.server.minimumWidth()
            self._server_width(max(SERVER_LEAST, was - (need() - goal)))
            if need() > most:
                self._server_width(was)
        if two and need() > most:
            # Still too wide (a half-screen window, a long language): one column, Picture under Connection.
            self._right.removeWidget(self.page.video_box)
            self._left.insertWidget(1, self.page.video_box)
            self._left.setStretchFactor(self.page.enhanced_box, 0)
            self._columns.setStretch(0, 1)
            self._columns.setStretch(1, 0)
            form.layout().activate()
        width = max(goal, min(need(), most))
        if width != self._card.width() + 40:
            self._card.setFixedWidth(width - 40)

    def _server_width(self, width: int) -> None:
        page = self.page
        for field in (page.server, page.key):
            field.setFixedWidth(width)
        page.server.setCursorPosition(0)  # a long address opens at its start
        for part in (page.key_row, page._key_section, page._connection, self.stream_page, page.form_widget):
            QCoreApplication.sendPostedEvents(part, QEvent.Type.LayoutRequest)  # their new least sizes now, not a turn later

    def _places_menu(self) -> None:
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        current = self.page._current()
        for output in self.page.outputs:
            if output.id in self.page._unpicked:
                continue
            action = menu.addAction(platform_logos.icon(output.service or "custom", 18, "RT"),
                                    self.page._card_text(output).split("\n")[0])
            action.setCheckable(True)
            action.setChecked(current is not None and output.id == current.id)
            action.triggered.connect(lambda _=False, pid=output.id: self._show(pid))
        menu.exec(self.switch.mapToGlobal(self.switch.rect().bottomLeft()))

    def _show(self, output_id: str) -> None:
        self.page.select_output(output_id)
        self.show_tab(self.tab)
        self._fit()

    # Details | Stream ------------------------------------------------------------------------------------

    def _service(self) -> str:
        """The shown place's platform when it has stream details, else ""."""
        from sprigcast.output import stream_details as sd

        output = self.page._current()
        return output.service if output is not None and output.service in sd.SERVICES else ""

    def _first_tab(self) -> str:
        from sprigcast.app.destinations import problem
        from sprigcast.output import stream_details as sd
        from sprigcast.output.keys import get_key

        service, output = self._service(), self.page._current()
        if not service or not sd.account(service):
            return "stream"
        return "stream" if problem(output, self.collection, lambda ref: bool(ref and get_key(ref))) else "details"

    def show_tab(self, tab: str) -> None:
        """Details reads its platform the first time it's shown (and again after another account signed in)."""
        from sprigcast.output import stream_details as sd

        service = self._service()
        self.tab = tab if service else "stream"
        self.page.help.setVisible(not service)
        details = self.tab == "details"
        self.tabs.setVisible(bool(service))
        if getattr(self, "_tab_bar", None) is not None:
            self._tab_bar.setVisible(bool(service))
        self.tabs.pick(self.tab)
        self.stream_page.setVisible(not details)
        self.details_page.setVisible(details)
        self._show_account()
        self.say("")
        if not details:
            return
        for pane in self.panes.values():
            pane.setVisible(pane.service == service)
        pane = self.panes.get(service)
        if pane is None:
            from sprigcast.app.stream_details_dialog import Jobs, Pane, places_for

            if self.jobs is None:
                self.jobs = Jobs(self)
            place = next(p for p in places_for(self.page.outputs) if p.service == service)
            pane = self.panes[service] = Pane(service, self, place.key_ref, place.vertical_key_ref,
                                              parent=self.details_page, wide=True)
            self._panes_box.addWidget(pane)
            self._flatten_pane(pane)
            pane.show()
        if not pane.reading and (not pane.loaded or pane.shown_account != sd.account(service)):
            pane.load()

    def _show_account(self) -> None:
        """Whose account the place uses, in a chip beside its name: the same on Details and Stream."""
        from sprigcast.output import stream_details as sd, twitch_auth

        output = self.page._current()
        service = (output.service if output is not None else "") or ""
        name = sd.account(service) if service else ""
        expired = bool(name) and service == "twitch" and twitch_auth.renew_refused()
        self.account.setText(f"{'⚠' if expired else '✓'}&nbsp; <b>{html.escape(_short_name(name or ''))}</b>")
        self.account.setToolTip(tr("Signed in as {name}", name=name) if name else "")
        if self.account.property("expired") != expired:
            self.account.setProperty("expired", expired)
            self.account.setStyleSheet(QUIET_CHIP.format(ink=theme.WARN if expired else theme.ACCENT))
        self.account.setVisible(bool(name))
        for label in getattr(self, "_account_names", ()):
            label.setText(_short_name(name or ""))
            label.setToolTip(name or "")
            label.setVisible(bool(name))

    # What Pane asks of the window it's in (StreamDetailsDialog has the same)

    def open_accounts(self, _parent, _service: str) -> None:
        self.show_tab("stream")  # this place's own Connection card signs in

    def reload(self, _service: str) -> None:
        """(Details reads again when it's shown: show_tab)"""

    def say(self, text: str, warn: bool = False, good: bool = False) -> None:
        """A line beside Save; "" says when changes here take effect."""
        from sprigcast.output import stream_details as sd

        if not text:
            text = (tr("Saves straight to {name}.", name=sd.LABELS[self._service()]) if self.tab == "details"
                    else tr("Changes apply next time you go live."))  # (Petal 408) a hint is a sentence
        colour = theme.WARN if warn else theme.ACCENT if good else theme.MUTED
        self.note.setStyleSheet(f"color: {colour}; background: transparent; font-weight: 600;")
        self.note.setText(tr(text))

    def refresh_save(self) -> None:
        self.save_button.setEnabled(not self._saving)

    def done(self, result: int) -> None:
        if self.jobs is not None:
            self.jobs.stop()
        super().done(self.DialogCode.Accepted if self._kept else result)  # (the place was saved, its details weren't)

    def _remove(self) -> None:
        """First click asks ("Remove?"), the second takes the place (and its saved key) away and saves."""
        button = self.page.remove_button
        if button.text() != tr("Remove?"):
            button.setText(tr("Remove?"))
            button.setStyleSheet(theme.button_style(12, "4px 14px") + (
                f"QPushButton {{ background: {theme.BAD}; color: #ffffff; border-color: {theme.BAD}; }}"))
            return
        self.page._remove()
        self.removed = True
        self._save()

    def _save(self) -> None:
        """The place, then any details that were changed; it closes once the platform has them."""
        if self._saving:
            return
        changed = [] if self.removed else [pane for pane in self.panes.values() if pane.changed()]
        for pane in changed:
            why = pane.gather()
            if isinstance(why, str):
                self._show_pane(pane)
                self.say(why, warn=True)
                return
        if not self.page.apply_to(self.collection):
            return
        self._kept = True
        self._send(changed)

    def _show_pane(self, pane) -> None:
        output = next((o for o in self.page.outputs if o.service == pane.service), None)
        if output is not None and self._service() != pane.service:
            self.page.select_output(output.id)
        self.show_tab("details")

    def _send(self, panes: list) -> None:
        from sprigcast.output import stream_details as sd

        self._saving = bool(panes)
        self.refresh_save()
        if not panes:
            self.accept()
            return
        pane, details = panes[0], panes[0].gather()
        label = sd.LABELS[pane.service]

        def sent(saved, error) -> None:
            if error is None:
                pane.saved(saved)
                if not saved.note:
                    self._send(panes[1:])
                    return
            self._saving = False
            self.refresh_save()
            self._show_pane(pane)
            if isinstance(error, sd.NeedsSignIn):
                pane.show_signed_out(str(error))
            else:
                self.say(saved.note if error is None else str(error) if isinstance(error, sd.DetailsError)
                         else f"Couldn't save to {label}.", warn=True)

        self.say(f"Saving to {label}…")
        self.jobs.run(sd.save, pane.service, details, pane.thumb_path, pane.key_ref, done=sent)
