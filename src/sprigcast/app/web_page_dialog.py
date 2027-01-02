"""A web page's settings, as one rounded card: where the page comes from, its size, its sound, how it
rests when it's not on screen, and its look. Same keys as sources/browser.py DEFAULTS.

    ╭ Web page ─────────────────────────────╮
    │ [ Link | File on this PC ]  [Interact]│
    │ https://…                             │
    │ Size  1920 × 1080      Frame rate …   │
    │ Sound      ○ Its own strip in SprigCast│
    │ Resting    ○ Sleep while not on screen │
    │            ○ Reload when on air        │
    │ ▸ Custom CSS                           │
    │ Reload page             Cancel  [Save] │
    ╰────────────────────────────────────────╯
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, combo, field_label
from sprigcast.app.card import section as card_section
from sprigcast.app.live_stage import Switch
from sprigcast.sources.browser import DEFAULT_CSS, DEFAULTS, STANDARD_FPS, ZOOMS, page_fps, page_zoom
from sprigcast.core.lang import tr, tt

SPIN_STYLE = (
    # (user 2026-12-03) the number big and in the middle of its box: no room kept for the hidden arrows
    f"QSpinBox {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
    f" padding: 6px 4px; color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 700; }}"
    f"QSpinBox:focus {{ border-color: {theme.ACCENT}; }}"
    "QSpinBox::up-button, QSpinBox::down-button { subcontrol-origin: margin; width: 0px; height: 0px; border: none; }"
)
CHIP = theme.button_style(15, "7px 14px")


def _muted(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
    return label


def _metrics_w(box) -> int:
    """The widest choice's words in a drop-down."""
    from PySide6.QtGui import QFontMetrics

    metrics = QFontMetrics(box.font())
    return max((metrics.horizontalAdvance(box.itemText(i)) for i in range(box.count())), default=0)


def _roomy(parent: QWidget | None) -> bool:
    """Room for two columns: a screen at least 820 points wide."""
    from sprigcast.app.card import screen_room

    try:
        room = screen_room(parent)
        return room is None or room.width() >= 820
    except Exception:  # noqa: BLE001
        return True


def _section(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    return card_section(tr(title), 10)


def _title(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
    return label


# Common sizes for the Size pick: (name, width, height).
SIZES = (
    ("Alert box", 800, 600),
    ("Chat", 400, 700),
    ("Whole canvas", 1920, 1080),
    ("Vertical canvas", 1080, 1920),
    ("Bar across the bottom", 1920, 120),
)



def sizes_for(canvas: tuple[int, int] | None) -> tuple[tuple[str, int, int], ...]:
    """SIZES, with Whole canvas at this canvas's own size (and Vertical canvas only for a landscape one)."""
    if not canvas:
        return SIZES
    w, h = int(canvas[0]), int(canvas[1])
    out = []
    for name, sw, sh in SIZES:
        if name == "Whole canvas":
            out.append((name, w, h))
        elif name == "Bar across the bottom":
            out.append((name, w, sh))
        elif name == "Vertical canvas" and h > w:
            continue  # this canvas is the vertical one: Whole canvas says it
        else:
            out.append((name, sw, sh))
    return tuple(out)


# The Sound pick: (key, name, what it does).
SOUND_CHOICES = (
    ("sprigcast", "In SprigCast", "Its own strip in Sound: set its volume, filters and where it's heard."),
    ("speakers", "Speakers Only", "Plays on your speakers only. Viewers hear it only if desktop sound is captured."),
    ("off", "Off", "No sound from this page at all."),
)


def link_text(text: str) -> str:
    """A pasted link as a page address: spaces trimmed, https:// added when it has no scheme ("streamelements.com/
    overlay/..." loads instead of failing as an unknown address)."""
    url = text.strip()
    if url and "://" not in url and not url.startswith(("about:", "data:", "file:")) and "." in url.split("/")[0]:
        url = "https://" + url
    return url


# Auto-fit: how far right and down the page draws something (text, pictures, video, a background or a border)
FIT_JS = r"""(() => {
  let right = 0, bottom = 0;
  for (const e of document.querySelectorAll("body *")) {
    const s = getComputedStyle(e);
    if (s.display === "none" || s.visibility === "hidden" || Number(s.opacity) === 0) continue;
    const box = e.getBoundingClientRect();
    if (box.width < 1 || box.height < 1) continue;
    const draws = (e.childElementCount === 0 && (e.textContent || "").trim()) ||
      /^(IMG|VIDEO|CANVAS|SVG|IFRAME|PICTURE)$/i.test(e.tagName) ||
      s.backgroundImage !== "none" || !/rgba\(0, 0, 0, 0\)|transparent/.test(s.backgroundColor) ||
      parseFloat(s.borderTopWidth) > 0;
    if (!draws) continue;
    right = Math.max(right, box.right);
    bottom = Math.max(bottom, box.bottom);
  }
  return [Math.ceil(right), Math.ceil(bottom)];
})()"""
PREVIEW_ID = "page-preview"  # the pop-up's own page in SprigCastPages (closed with the pop-up)
PREVIEW_FPS = 10  # the preview page draws at this rate...
PREVIEW_SHOW_MS = 250  # ...and the pop-up shows its newest picture this often: light while you set it up
PREVIEW_WAIT_MS = 700  # a change to the link, size or look shows this long after the last key


class PagePreview(QLabel):
    """Live preview (user 2026-12-16): the page as it will look, while the pop-up is open, before Add. It runs in
    SprigCastPages like any page, silent, at PREVIEW_FPS, and closes with the pop-up."""

    def __init__(self, parent=None):
        from PySide6.QtCore import QTimer

        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(150)
        self.setStyleSheet(f"QLabel {{ background: {theme.CARD}; border: 1px solid {theme.EDGE};"
                           f" border-radius: 12px; color: {theme.MUTED}; }}")
        self.setText(tr("Paste a link or pick a file to see the page here."))
        self.setWordWrap(True)
        self._settings: dict[str, Any] | None = None
        self._open = False
        self._shown_any = False
        self._timer = QTimer(self)
        self._timer.setInterval(PREVIEW_SHOW_MS)
        self._timer.timeout.connect(self._show_newest)

    @staticmethod
    def host():
        from sprigcast.sources import browser

        host = browser._host
        return host if host is not None and hasattr(host, "take") and hasattr(host, "open") else None

    def show_page(self, settings: dict[str, Any]) -> None:
        host = self.host()
        has_page = bool(str(settings.get("file", "") or "").strip()) or \
            str(settings.get("url", "") or "").strip() not in ("", "https://", "http://")
        if host is None or not has_page:
            self.stop()
            if host is None:
                self.setText(tr("The preview needs SprigCast's page helper."))
            return
        page = {**settings, "mute": True, "custom_fps": True, "fps": PREVIEW_FPS, "keep_running": True}
        if page == self._settings:
            return
        self._settings = page
        host.open(PREVIEW_ID, page)
        self._open = True
        if not self._shown_any:
            self.setText(tr("Loading the page…"))
        self._timer.start()

    def _show_newest(self) -> None:
        host = self.host()
        frame = host.take(PREVIEW_ID) if host is not None else None
        if frame is None:
            return
        from PySide6.QtGui import QImage, QPainter, QPixmap

        h, w = frame.shape[:2]
        image = QImage(frame.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        box = self.contentsRect().size()
        scaled = image.scaled(box, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        # A checkerboard under it, so a see-through page reads as see-through
        canvas = QPixmap(scaled.size())
        canvas.fill(Qt.GlobalColor.transparent)
        from sprigcast.app.filters_dialog import _checker_brush  # the Filters pop-up's soft theme checkerboard

        painter = QPainter(canvas)
        painter.fillRect(canvas.rect(), _checker_brush())
        painter.drawImage(0, 0, scaled)
        painter.end()
        self.setPixmap(canvas)
        self._shown_any = True

    def stop(self) -> None:
        self._timer.stop()
        if self._open:
            host = self.host()
            if host is not None:
                host.close(PREVIEW_ID)
            self._open = False
        self._settings = None


class WebPageDialog(CardDialog):
    """New or change a web page. values() gives the settings; on_reload (when set) reloads it now, and
    on_interact(dialog) (when set) opens the page on screen to click and type in. It may return that window,
    which then closes with this card."""

    def __init__(self, title: str, settings: dict[str, Any], parent: QWidget | None = None,
                 on_reload: Callable[[], None] | None = None, primary: str = "Save",
                 on_interact: Callable[[QWidget], Any] | None = None, canvas: tuple[int, int] | None = None):
        """canvas: the size of the canvas the page goes on (its Whole canvas size in Common sizes)."""
        # (user 2026-12-09 "organize this as well") two columns like the Camera pop-up when the screen has room:
        # where it comes from and its size on the left, how it behaves and its CSS on the right
        self.wide = _roomy(parent)  # (else one column, as before)
        super().__init__(title, parent, width=760 if self.wide else 460)
        from sprigcast.app import icons
        from sprigcast.app.by_bloom import title_icon
        from sprigcast.app.card import section_title
        from sprigcast.app.segmented import room_for_bold, segmented_style

        self.flat = not settings.get("phone")  # (0.8 flat, Petal set 11) the one leaf shape
        if not self.flat:
            self.add_close(*title_icon("browser"))
        s = {**DEFAULTS, **settings}
        self.switches: dict[str, Switch] = {}
        self.switch_names: dict[str, QLabel] = {}

        # (V1 mockup 48) Source: Interact and Reload as round icons by the title, Link | File on This PC as one pill.
        where, box = _section()
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(section_title(tt("Source")))
        top.addStretch(1)

        def round_button(icon: str, tip: str) -> QPushButton:
            from PySide6.QtCore import QSize

            button = QPushButton()
            button.setIcon(icons.icon(icon, theme.TEXT_BRIGHT, 16))
            button.setIconSize(QSize(16, 16))
            button.setFixedSize(30, 30)
            button.setToolTip(tt(tip))
            button.setAccessibleName(tt(tip))
            button.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
                                 " border-radius: 15px; }"
                                 f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; border-color: {theme.ACCENT}; }}")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            top.addWidget(button)
            return button

        self._interact_window: Any = None
        if on_interact is not None:  # the page itself, to sign in, close a banner or press a button
            interact = round_button("hand", "Interact")
            interact.setToolTip(tr("Interact: open the page to click, type and scroll in it"))
            interact.clicked.connect(lambda: self._interact(on_interact))
            self.interact_button = interact
        if on_reload is not None:  # load the page again now, like pressing F5
            reload = round_button("reload", "Reload page")
            reload.setToolTip(tr("Reload page: load it again now, like pressing F5"))
            reload.clicked.connect(on_reload)
            self.reload_button = reload
        box.addLayout(top)
        pill = QFrame()
        pill.setObjectName("segmented")
        pill.setStyleSheet(segmented_style())
        tabs = QHBoxLayout(pill)
        tabs.setContentsMargins(3, 3, 3, 3)
        tabs.setSpacing(2)
        self.link_tab, self.file_tab = QPushButton(tt("Link")), QPushButton(tt("File on this PC"))
        for tab in (self.link_tab, self.file_tab):
            tab.setCheckable(True)
            tab.setAutoExclusive(True)
            tab.setAutoDefault(False)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            room_for_bold(tab)
            tabs.addWidget(tab, 1)
        box.addWidget(pill)
        self.url = self.line_edit("Paste the page's link, like an alert box or chat widget")
        globe = self.url.addAction(icons.icon("globe", theme.LABEL, 14), self.url.ActionPosition.LeadingPosition)
        from PySide6.QtWidgets import QToolButton

        from sprigcast.app import a11y

        a11y.name_field(self.url, tr("Link"))  # (Dew, build 18) the box and its globe had no name for screen readers
        for button in self.url.findChildren(QToolButton):
            if button.defaultAction() is globe:
                button.setAccessibleName(tr("Link"))
        url = str(s.get("url", "") or "")
        self.url.setText("" if url in ("https://", "http://") else url)
        box.addWidget(self.url)
        # Smart links (user 2026-12-16): what a known service's link was recognised as, and what it set
        self.kind_note = _muted("")
        self.kind_note.setWordWrap(True)
        self.kind_note.hide()
        box.addWidget(self.kind_note)
        file_row = QHBoxLayout()
        self.file = self.line_edit("Pick an .html file")
        self.file.setText(str(s.get("file", "") or ""))
        browse = QPushButton(tt("Choose…"))
        browse.setStyleSheet(theme.button_style(12, "6px 12px"))
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.clicked.connect(self._pick_file)
        file_row.addWidget(self.file, 1)
        file_row.addWidget(browse)
        self.file_box = QWidget()
        self.file_box.setLayout(file_row)
        file_row.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.file_box)
        self.link_tab.toggled.connect(self._show_where)
        (self.file_tab if self.file.text() else self.link_tab).setChecked(True)
        self._show_where()
        self.body.addWidget(where)

        # Live preview: the page itself, before Add (user 2026-12-16)
        preview_card, box = _section(tt("Preview"))
        self.preview = PagePreview()
        box.addWidget(self.preview)
        self.body.addWidget(preview_card)

        # Size and frame rate, side by side (V1 mockup 48: Display, the rate as one drop-down).
        look, box = _section(tt("Display"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        # (user 2026-12-16) the resolution is the streamer's to set, as in OBS: a new page starts at the canvas's size
        grid.addWidget(field_label("Resolution"), 0, 0)
        self.width_box, self.height_box = self._spin(int(s["width"]), 1, 7680), self._spin(int(s["height"]), 1, 7680)
        self.width_box.setAccessibleName(tr("Width"))  # (Dew, build 18) a screen reader said nothing on them
        self.height_box.setAccessibleName(tr("Height"))
        size = QHBoxLayout()
        size.setSpacing(10)
        size.addWidget(self.width_box)
        size.addWidget(_muted("×"))
        size.addWidget(self.height_box)
        size.addStretch(1)
        grid.addLayout(size, 1, 0)
        # Common sizes in one pick (OBS asks for numbers only): fills the two boxes, which stay yours to change.
        self.size_pick = combo(6)
        self.size_pick.addItem(tr("Common sizes…"), None)
        for name, w, h in sizes_for(canvas):
            self.size_pick.addItem(tr("{name}: {w} × {h}", name=tt(name), w=w, h=h), (w, h))
        self.size_pick.setToolTip(tr("Pick a usual size for this kind of page. You can still type your own."))
        self.size_pick.setAccessibleName(tr("Common sizes"))
        self.size_pick.activated.connect(self._pick_size)
        grid.addWidget(self.size_pick, 2, 0)
        # Auto-fit (user 2026-12-16): the Resolution of what the page really draws, measured in the preview
        self.fit_button = QPushButton(tt("Fit to page"))
        self.fit_button.setToolTip(tr("Sets the Resolution to the size of what the page shows now (see Preview), so "
                                      "it lines up without empty space around it."))
        self.fit_button.setAutoDefault(False)
        self.fit_button.setStyleSheet(theme.button_style(12, "6px 12px"))  # same as Browse
        self.fit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fit_button.clicked.connect(self._fit)
        grid.addWidget(self.fit_button, 3, 0)
        self.fit_note = _muted("")
        self.fit_note.setWordWrap(True)
        self.fit_note.hide()
        grid.addWidget(self.fit_note, 4, 0, 1, 2)
        grid.addWidget(field_label("Frame rate"), 0, 1)
        rate = QHBoxLayout()
        rate.setSpacing(8)
        fps = page_fps(settings)  # the page's own settings: an older page at 60 counts as custom
        self.custom_fps = self._switch("custom_fps", fps != STANDARD_FPS or bool(settings.get("custom_fps")))
        rate.addWidget(self.custom_fps)
        self.fps_box = self._spin(fps if fps != STANDARD_FPS else int(s["fps"] or STANDARD_FPS), 1, 120)
        self.fps_box.setAccessibleName(tr("FPS"))
        self.fps_note = _muted(f"Standard ({STANDARD_FPS})")
        rate.addWidget(self.fps_note)
        rate.addWidget(self.fps_box)
        # The switch and number stay as what's saved; the drop-down sets them: the standard rate, or your own.
        for widget in (self.custom_fps, self.fps_note, self.fps_box):
            widget.hide()
        self.rate = combo(6)
        own = self.fps_box.value() if self.custom_fps.isChecked() else None
        for value in sorted({15, 24, 48, 60, *([own] if own else [])}):
            if value < STANDARD_FPS:
                self.rate.addItem(str(value), value)
        self.rate.addItem(str(STANDARD_FPS), None)  # the standard rate: lighter, and right for most alerts
        for value in sorted({48, 60, *([own] if own and own > STANDARD_FPS else [])}):
            self.rate.addItem(str(value), value)
        self.rate.setCurrentIndex(max(0, self.rate.findData(own)))
        self.rate.setToolTip(tr("Most alerts and widgets look right at the standard rate ({value}), and it's lighter. "
                                "Pick more for smooth animations.", value=STANDARD_FPS))
        self.rate.setAccessibleName(tr("Frame rate"))
        self.rate.currentIndexChanged.connect(self._pick_rate)
        font = self.rate.font()
        font.setPixelSize(15)
        self.rate.setFont(font)
        # (user 2026-12-09 "way too long") its padding (10 a side), the chevron (30) and two digits
        self.rate.setFixedWidth(_metrics_w(self.rate) + 10 * 2 + 30 + 2 + 6)
        rate.addWidget(self.rate)
        rate.addStretch(1)
        grid.addLayout(rate, 1, 1)
        # Page zoom: text and pictures bigger or smaller in the same size of leaf (a chat too small to read).
        self.zoom = combo(6)
        zoom = page_zoom(s)
        for value in sorted({*ZOOMS, zoom}):
            self.zoom.addItem(tr("Zoom {value}%", value=round(value * 100)), value)
        self.zoom.setCurrentIndex(max(0, self.zoom.findData(zoom)))
        self.zoom.setToolTip(tr("Makes the page's text and pictures bigger or smaller, like zoom in a browser."))
        self.zoom.setAccessibleName(tr("Page zoom"))
        self.zoom.setFont(font)
        self.zoom.setFixedWidth(_metrics_w(self.zoom) + 10 * 2 + 30 + 6)
        grid.addWidget(self.zoom, 2, 1)
        grid.setColumnStretch(1, 1)
        self.custom_fps.toggled.connect(self._show_fps)
        box.addLayout(grid)
        self.body.addWidget(look)

        # Its sound: one pick of three, instead of two switches that could fight (Sound in SprigCast + Silent).
        sound_card, box = _section(tt("Sound"))
        pill = QFrame()
        pill.setObjectName("segmented")
        pill.setStyleSheet(segmented_style())
        row = QHBoxLayout(pill)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.sound_tabs: dict[str, QPushButton] = {}
        for key, name, tip in SOUND_CHOICES:
            tab = QPushButton(tt(name))
            tab.setCheckable(True)
            tab.setAutoExclusive(True)
            tab.setAutoDefault(False)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.setToolTip(tr(tip))
            room_for_bold(tab)
            row.addWidget(tab, 1)
            self.sound_tabs[key] = tab
        box.addWidget(pill)
        self.sound_note = _muted("")
        self.sound_note.setWordWrap(True)
        box.addWidget(self.sound_note)
        self._was_to_mixer = bool(s["audio_to_mixer"])
        picked = "off" if s["mute"] else "sprigcast" if s["audio_to_mixer"] else "speakers"
        self.sound_tabs[picked].setChecked(True)
        for tab in self.sound_tabs.values():
            tab.toggled.connect(lambda _on: self._show_sound())
        self._show_sound()
        self.body.addWidget(sound_card)

        # How it rests.
        how, box = _section(tt("Behavior"))
        self._switch_row(box, "sleep", not bool(s["keep_running"]), "Sleep while not on screen",
                         "Closes the page while it's off screen, so it uses nothing.")
        self._switch_row(box, "reload_on_air", bool(s.get("reload_on_air", False)), "Reload when on air",
                         "Starts the page fresh each time a bloom with it goes on air.")
        self.body.addWidget(how)

        # Style switches instead of CSS (user 2026-12-16): the usual fixes in one tap each
        style, box = _section(tt("Style"))
        self._switch_row(box, "see_through", bool(s.get("see_through", False)), "See-through background",
                         "Hides the page's own background, so only its alerts, chat or widgets show on stream.")
        self._switch_row(box, "hide_scrollbars", bool(s.get("hide_scrollbars", False)), "Hide scroll bars",
                         "No scroll bars on the page, even when it's longer than the sprig.")
        self._switch_row(box, "outline_text", bool(s.get("outline_text", False)), "Outline text",
                         "A thin dark edge around the page's text, so chat reads on any background.")
        self.body.addWidget(style)

        # Custom CSS, folded away until you want it.
        # (mockup 48) its own card, the title and a chevron that opens it
        css_card, css_box = _section()
        self.css_toggle = QPushButton()
        self.css_toggle.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.TEXT_BRIGHT};"
                                      f" font-size: {theme.SECTION_TITLE_PX}px; font-weight: 800; text-align: left;"
                                      " padding: 0px; }")
        self.css_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.css_toggle.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the chevron at the far right
        self.css_toggle.clicked.connect(lambda: self._show_css(not self.css.isVisible()))
        self.css = QPlainTextEdit(str(s.get("css", DEFAULT_CSS)))
        self.css.setFixedHeight(96)
        self.css.setStyleSheet(f"QPlainTextEdit {{ background: {theme.CARD}; border: 1px solid {theme.EDGE_STRONG};"
                               f" border-radius: 14px; padding: 8px; color: {theme.TEXT};"
                               f" {theme.MONO_CSS} }}")
        css_box.addWidget(self.css_toggle)
        css_box.addWidget(self.css)
        self.body.addWidget(css_card)
        self._show_css(self.css.toPlainText().strip() not in ("", DEFAULT_CSS))

        if self.flat:
            self._flat_leaf(top, where, preview_card, (look, how, style, css_card))
            self.body.removeWidget(sound_card)  # (its pick is the Sound row now)
            sound_card.hide()
        yes = self.add_buttons(tr(primary))
        self.yes = yes
        if self.flat:
            self.foot_edge(16)
        elif self.wide:
            self._two_columns((where, look, preview_card), (sound_card, how, style, css_card))
        # Smart links fill in a NEW page only, and only what the streamer hasn't changed by hand since.
        self.suggested_name = ""
        self._canvas = canvas
        self._auto = {"size": (self.width_box.value(), self.height_box.value()), "sound": self._sound()}
        if primary == "Add":
            self.url.textChanged.connect(self._recognise)
        from PySide6.QtCore import QTimer

        self._preview_wait = QTimer(self)
        self._preview_wait.setSingleShot(True)
        self._preview_wait.setInterval(PREVIEW_WAIT_MS)
        self._preview_wait.timeout.connect(lambda: self.preview.show_page(self.values()))
        for changed in (self.url.textChanged, self.file.textChanged, self.width_box.valueChanged,
                        self.height_box.valueChanged, self.css.textChanged, self.zoom.currentIndexChanged,
                        self.link_tab.toggled, *(self.switches[key].toggled
                                                 for key in ("see_through", "hide_scrollbars", "outline_text"))):
            changed.connect(lambda *_: self._preview_wait.start())
        self.finished.connect(lambda _code: self.preview.stop())
        self._preview_wait.start()  # the page as it is now

    def _recognise(self, link: str) -> None:
        from sprigcast.app.page_kinds import hint, recognise

        from sprigcast.sources.browser import is_link

        typed = link_text(link)
        if typed and "://" not in typed and not typed.startswith(("about:", "data:", "file:")):
            typed = "https://" + typed
        if typed and typed not in ("https://", "http://") and not is_link(typed):
            # (Dew, 0.7 build 18 overnight, C18: "not a link at all" was saved and tried for ever)
            self.kind_note.setText(tr("That isn't a link. Paste the page's address, like https://example.com/alerts"))
            self.kind_note.show()
            self.suggested_name = ""
            return
        kind = recognise(link)
        if kind is None:
            self.kind_note.hide()
            self.suggested_name = ""
            return
        size = kind.size or (tuple(self._canvas) if self._canvas else (1920, 1080))
        if (self.width_box.value(), self.height_box.value()) == self._auto["size"]:  # untouched: follows the link
            self.width_box.setValue(int(size[0]))
            self.height_box.setValue(int(size[1]))
            self._auto["size"] = (int(size[0]), int(size[1]))
        if self._sound() == self._auto["sound"]:
            self.sound_tabs[kind.sound].setChecked(True)
            self._auto["sound"] = kind.sound
        self.suggested_name = kind.name
        self.kind_note.setText(hint(kind, (self.width_box.value(), self.height_box.value())))
        self.kind_note.show()

    def _two_columns(self, left_frames, right_frames) -> None:
        at = self.body.indexOf(left_frames[0])
        row = QHBoxLayout()
        row.setSpacing(self.body.spacing())
        for frames in (left_frames, right_frames):
            col = QVBoxLayout()
            col.setSpacing(self.body.spacing())
            for frame in frames:
                self.body.removeWidget(frame)
                col.addWidget(frame)
            col.addStretch(1)
            row.addLayout(col, 1)
        self.body.insertLayout(at, row)

    # Pieces -----------------------------------------------------------------------

    def _spin(self, value: int, low: int, high: int) -> QSpinBox:
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(value)
        box.setStyleSheet(SPIN_STYLE)
        box.setFixedSize(84, 36)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return box

    def _switch(self, key: str, on: bool) -> Switch:
        switch = Switch()
        switch.setChecked(on)
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switches[key] = switch
        return switch

    def _flat_leaf(self, top: QHBoxLayout, where: QFrame, preview_card: QFrame, folded: tuple) -> None:
        """From, the link (or file), Sound and See-Through as the everyday rows; Display, Behavior, the other
        Style switches and Custom CSS under More, nothing removed. Interact and Reload ride in the title bar."""
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        shell = LeafShell(self, "browser")
        self.heading.setText(tt("Web Page"))
        for button in (getattr(self, "interact_button", None), getattr(self, "reload_button", None)):
            if button is not None:
                self._head.layout().addWidget(button)
        shell.row(tt("From"), self.link_tab.parentWidget())
        page = QWidget()
        both = QHBoxLayout(page)
        both.setContentsMargins(0, 0, 0, 0)
        both.addWidget(self.url)
        both.addWidget(self.file_box)
        page.setMinimumWidth(280)
        line = shell.row(tt("Link"), page)
        self._where_name = line.layout().itemAt(0).widget()
        self.link_tab.toggled.connect(lambda on: self._where_name.setText(tt("Link") if on else tt("File")))
        self._where_name.setText(tt("Link") if self.link_tab.isChecked() else tt("File"))
        shell.note(self.kind_note)
        shell.row(tt("Sound"), next(iter(self.sound_tabs.values())).parentWidget())
        shell.note(self.sound_note)
        self.switch_names["see_through"].hide()
        clear = shell.row(tt("See-through background"), self.switches["see_through"])
        clear.setToolTip(self.switches["see_through"].toolTip())
        self.body.removeWidget(where)
        where.hide()
        self.body.removeWidget(preview_card)
        preview_card.hide()
        self.preview.setFixedHeight(104)
        shell.picture(self.preview)
        more = shell.more_layout()
        for frame in folded:
            self.body.removeWidget(frame)
            frame.setStyleSheet(f"#{frame.objectName()} {{ background: transparent; border: none; }}")
            frame.layout().setContentsMargins(0, 0, 0, 0)
            more.addWidget(frame)
        shell.name(leaf_name() or tt("Web Page"))
        shell.finish(["Size", "Frame Rate", "Zoom", "Sleep", "Reload", "Style", "Custom CSS"])

    def _switch_row(self, box: QVBoxLayout, key: str, on: bool, title: str, note: str) -> None:
        """(mockup 48) the name left, the switch right; what it does on hover."""
        row = QHBoxLayout()
        row.setSpacing(12)
        switch = self._switch(key, on)
        name = _title(tt(title))
        for widget in (name, switch):
            widget.setToolTip(tr(note))
        switch.setAccessibleName(tr(title))
        row.addWidget(name, 1)
        row.addWidget(switch)
        box.addLayout(row)
        self.switch_names[key] = name

    def _interact(self, on_interact: Callable[[QWidget], Any]) -> None:
        # The window stays open when this card goes, until it's closed itself (user 2027-01-01: a keyboard game
        # closed with the card when they clicked outside it); whoever opens it keeps it (main_window._interact)
        self._interact_window = on_interact(self)

    def _show_where(self) -> None:
        link = self.link_tab.isChecked()
        self.url.setVisible(link)
        self.file_box.setVisible(not link)

    def _show_fps(self) -> None:
        """The switch turned by hand (or a test): the drop-down follows."""
        want = self.fps_box.value() if self.custom_fps.isChecked() else None
        at = self.rate.findData(want)
        if at < 0:
            self.rate.addItem(str(want), want)
            at = self.rate.count() - 1
        self.rate.blockSignals(True)
        self.rate.setCurrentIndex(at)
        self.rate.blockSignals(False)

    def _pick_rate(self, _index: int) -> None:
        value = self.rate.currentData()
        self.custom_fps.blockSignals(True)
        self.custom_fps.setChecked(value is not None)
        self.custom_fps.blockSignals(False)
        if value is not None:
            self.fps_box.setValue(int(value))

    def _sound(self) -> str:
        return next((key for key, tab in self.sound_tabs.items() if tab.isChecked()), "sprigcast")

    def _show_sound(self) -> None:
        self.sound_note.setText(tr(next(tip for key, _name, tip in SOUND_CHOICES if key == self._sound())))

    def _pick_size(self, _index: int) -> None:
        size = self.size_pick.currentData()
        if size:
            self.width_box.setValue(size[0])
            self.height_box.setValue(size[1])
        self.size_pick.setCurrentIndex(0)  # a pick, not a setting: the boxes say the size

    def _fit(self) -> None:
        host = PagePreview.host()
        if host is None or not self.preview._open:
            self._say_fit(tr("Paste a link or pick a file first: the size comes from the preview."))
            return
        ok, value = host.eval(PREVIEW_ID, FIT_JS, timeout=2.0)
        if not ok or not isinstance(value, list) or len(value) != 2:
            self._say_fit(tr("The page didn't answer yet: try again once the preview shows it."))
            return
        w, h = (int(v) + (int(v) % 2) for v in value)  # even numbers suit encoders
        if w < 8 or h < 8:
            self._say_fit(tr("Nothing on the page to fit yet. An alert box shows only during an alert: use Common "
                             "sizes for it."))
            return
        self.width_box.setValue(min(w, 7680))
        self.height_box.setValue(min(h, 7680))
        self._say_fit(tr("Fitted to what the page shows: {w} × {h}.", w=w, h=h))

    def _say_fit(self, text: str) -> None:
        self.fit_note.setText(text)
        self.fit_note.show()

    def _show_css(self, shown: bool) -> None:
        self.css.setVisible(shown)
        from sprigcast.app import icons

        self.css_toggle.setText(tt("Custom CSS"))
        self.css_toggle.setIcon(icons.icon("chevron-up" if shown else "chevron-down", theme.TEXT_BRIGHT, 16))

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose a page"), self.file.text(), tr("Web page (*.html *.htm)"))
        if path:
            self.file.setText(path)

    def values(self) -> dict[str, Any]:
        link = self.link_tab.isChecked()
        url = link_text(self.url.text())
        sound = self._sound()
        return {
            "url": url or "https://",
            "file": "" if link else self.file.text().strip(),
            "width": self.width_box.value(),
            "height": self.height_box.value(),
            "custom_fps": self.custom_fps.isChecked(),
            "fps": self.fps_box.value() if self.custom_fps.isChecked() else STANDARD_FPS,
            "css": self.css.toPlainText(),
            "mute": sound == "off",
            # Off keeps where the sound went, so turning it back on lands where it was (Silent alone did).
            "audio_to_mixer": sound != "speakers" if sound != "off" else self._was_to_mixer,
            "zoom": float(self.zoom.currentData() or 1.0),
            "keep_running": not self.switches["sleep"].isChecked(),
            "reload_on_air": self.switches["reload_on_air"].isChecked(),
            "see_through": self.switches["see_through"].isChecked(),
            "hide_scrollbars": self.switches["hide_scrollbars"].isChecked(),
            "outline_text": self.switches["outline_text"].isChecked(),
        }
