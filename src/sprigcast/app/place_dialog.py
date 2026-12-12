"""A place's own pop-up over Live (Version 1 mockup "placePop"): the gear on a Destinations row opens it.

It is Settings → Stream's form for that one place (StreamPage, so every row, rule and save is the same), laid out
as the mockup draws it: the logo, the name with a ▾ to switch places, Active and Twitch's Test only, a round ×;
Connection (and Twitch's Enhanced Broadcasting) on the left, Picture on the right; Remove and Save at the foot.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import PILL_SHAPE, PRIMARY_PILL, CardDialog
from sprigcast.app.stream_dialog import PAGE_STYLE, StreamPage
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

EXPERT = "settings/expert"  # (settings_window.EXPERT: the same Expert settings switch)
WIDE, NARROW = 1040, 960  # Twitch has Enhanced Broadcasting too
LABEL_W, FIELD_W, CANVAS_W, EXTRA_W = 96, 120, 232, 206  # the mockup's label column, number boxes and canvas switch


def _room() -> int:
    """How wide the card may be: the screen's free width, less a little."""
    screen = QGuiApplication.primaryScreen()
    return screen.availableGeometry().width() - 24 if screen is not None else WIDE


def _width(collection: SceneCollection, output_id: str | None, room: bool = True) -> int:
    """The card's width: the mockup's, or the screen's when that's narrower (room=False: the mockup's)."""
    output = next((o for o in collection.outputs if o.id == output_id), None)
    want = WIDE if output is not None and output.service == "twitch" else NARROW
    return max(640, min(want, _room())) if room else want


class PlaceDialog(CardDialog):
    """modal(PlaceDialog(collection, output_id)); accepted means saved into the collection (apply_to)."""

    def __init__(self, collection: SceneCollection, output_id: str | None, parent: QWidget | None = None,
                 live_ids=(), other_paths_ids=()):
        width = _width(collection, output_id)
        super().__init__("Place", parent, width=width)
        self.collection = collection
        self.heading.hide()  # the place's own logo and name head the card
        page = self.page = StreamPage(collection, parent=self)
        page.hide()  # its list of places stays behind (the ▾ switches places); only the form is shown
        page.other_paths_ids = set(other_paths_ids)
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
        form.setStyleSheet(PAGE_STYLE)
        groups = form.layout()
        groups.setContentsMargins(0, 0, 0, 0)

        # The heading: logo, name, ▾ | Active, Test only | ×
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
        hero.addStretch(1)
        close = theme.make_cross(QPushButton(), 32, red=True)
        close.setToolTip(tt("Close"))
        close.setAccessibleName(tt("Close"))
        close.clicked.connect(self.reject)
        hero.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)

        # Two columns: Connection and Enhanced Broadcasting | Picture
        at = groups.indexOf(page._connection)
        for card in (page._connection, page.enhanced_box, page.video_box):
            groups.removeWidget(card)
        columns = self._columns = QHBoxLayout()
        columns.setSpacing(14)
        left, right = self._left, self._right = QVBoxLayout(), QVBoxLayout()
        for column, cards in ((left, (page._connection, page.enhanced_box)), (right, (page.video_box,))):
            column.setSpacing(14)
            for card in cards:
                column.addWidget(card)
            column.addStretch(1)
            columns.addLayout(column, 1)  # two even columns, as the mockup
        groups.insertLayout(at, columns)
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
        self.save_button.clicked.connect(self._save)
        foot.addWidget(self.save_button)
        last = groups.itemAt(groups.count() - 1)
        if last is not None and last.spacerItem() is not None:  # no stretch under the foot: just as tall as needed
            groups.takeAt(groups.count() - 1)
        self.body.setContentsMargins(20, 6, 16, 6)  # (a little more room for the two columns)
        self.body.addWidget(form)
        self.removed = False
        # (user 2026-12-10: signing in to YouTube clipped Picture and Save) the form changes after it opens (the
        # account chip, Sign Out, a sign-in error): fit the card again whenever its rows ask for new room
        self._refit = QTimer(self, singleShot=True, interval=0)
        self._refit.timeout.connect(self._fit)
        form.installEventFilter(self)

    def _as_mockup(self, page: StreamPage, hero) -> None:
        """The cards as the V1 mockup draws them (placePop), in the app's own card, field and switch styles:
        titles without the leaf, labels on the left in a short column, the account line across the card, no
        helper lines; the Service picker stays in Settings → Stream (a place's service is set when it's added)."""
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
        # Left out, as in the mockup: the Service row and the helper lines (they stay in Settings → Stream).
        for widget in (page.service, page.help, page.limits, page.video_note, page.enhanced_intro,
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
                     if combo is page.size_box else "60 fps"]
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
        if event.type() == QEvent.Type.LayoutRequest and self.isVisible():
            self._refit.start()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        QTimer.singleShot(0, self, self._fit)  # once its rows are filled in and its fonts and styles are in place

    def _fit(self) -> None:
        """Wider than the mockup when a language needs it (French, Spanish), up to the screen; on a small screen
        (1024 wide) size and frame rate shorten ("1920×1080 (can…") rather than the card running off the edge."""
        mockup = _width(self.collection, self.page._current().id if self.page._current() else None, room=False)
        most = _room()
        form = self.page.form_widget
        need = lambda: form.minimumSizeHint().width() + 36 + 6 + 12 + 40  # body, holder, scroll bar, shadow
        if most < mockup or need() > most:
            for combo, letters in ((self.page.size_box, 9), (self.page.fps, 6)):
                combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                combo.setMinimumContentsLength(letters)
                combo.setMinimumWidth(0)  # (card.fit_width pinned the 12-letter minimum: the shorter one instead)
                combo.setMinimumWidth(min(combo.minimumSizeHint().width(), combo.sizeHint().width()))  # (Qt keeps the old hint)
            form.layout().activate()
        if need() > most and self._right.indexOf(self.page.video_box) >= 0:
            # Still too wide (a half-screen window, a long language): one column, Picture under Connection.
            self._right.removeWidget(self.page.video_box)
            self._left.insertWidget(1, self.page.video_box)
            self._columns.setStretch(0, 1)
            self._columns.setStretch(1, 0)
            form.layout().activate()
        width = max(min(mockup, most), min(need(), most))
        if width != self._card.width() + 40:
            self._card.setFixedWidth(width - 40)

    def _places_menu(self) -> None:
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        current = self.page._current()
        for output in self.page.outputs:
            if output.id in self.page._unpicked:
                continue
            action = menu.addAction(QIcon(platform_logos.mark(output.service or "custom", 18, 2.0)),
                                    self.page._card_text(output).split("\n")[0])
            action.setCheckable(True)
            action.setChecked(current is not None and output.id == current.id)
            action.triggered.connect(lambda _=False, pid=output.id: self._show(pid))
        menu.exec(self.switch.mapToGlobal(self.switch.rect().bottomLeft()))

    def _show(self, output_id: str) -> None:
        self.page.select_output(output_id)
        self._fit()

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
        if self.page.apply_to(self.collection):
            self.accept()
