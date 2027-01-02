"""Tools > Brand Kit > Lights (0.7, user 2026-12-20): Wi-Fi lights the way Elgato's Control Center shows them (Elgato, Philips
Hue, LIFX, Govee, Nanoleaf, WiZ, Yeelight: light_kinds/). Each light: its name,
an on/off switch, a temperature slider (cool on the left, warm on the right, as Control Center) and a brightness
slider. Find Lights looks on the home Wi-Fi; a Hue Bridge or Nanoleaf shows a Pair button after its one button
press; an Elgato, WiZ or Yeelight can also be added by its address.

With lights added: Going Live and Stream Ends rules here, and each bloom's own under its right-click > Lights
(key_lights.py). With none added, this window is the only place lights show (user 2026-12-20).

A light that shows colors also gets a row of color dots (White first, then the common colors, then + for any
color). The Viewers page lets chat and a reward change them (light_viewers.py).

Light: nothing is asked of a light while this window is closed, except what a rule or hotkey sends. Sliders send
their newest value only (key_lights.change), and the window hears answers through one queued signal.
"""

from __future__ import annotations

import logging
import sys
import threading

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast import key_lights, light_viewers
from sprigcast.app import pop_look, theme
from sprigcast.app.card import CardDialog, combo
from sprigcast.app.labels import literal
from sprigcast.app.live_stage import Switch
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PAGES = (("lights", "Your Lights"), ("add", "Add Lights"), ("rules", "Rules"), ("viewers", "Viewers"))
SWATCHES = (("", "White"), ("#ff0000", "Red"), ("#ff8000", "Orange"), ("#ffff00", "Yellow"), ("#00ff00", "Green"),
            ("#00ffff", "Cyan"), ("#0000ff", "Blue"), ("#8000ff", "Purple"), ("#ff6eb4", "Pink"))
WHO_NAMES = (("everyone", "Everyone"), ("subscribers", "Subscribers"), ("vips", "VIPs"), ("moderators", "Moderators"))
LABEL_W = 96
LOOK_MS, LOOK_LESS = 3000, 10  # how often the open window asks each light; one that doesn't answer: every 10th time
# (Dew, build 18, F7; Petal) "Going Live: Turn Off" read as if going live turned the lights off by itself
RULE_CHOICES = (("", "Leave Alone"), (key_lights.USE, "As They Are Now"), (key_lights.ON, "Lights On"),
                (key_lights.OFF, "Lights Off"))
COOL_EDGE, WARM_EDGE = "#a9d4f5", "#f7b267"  # Control Center's temperature track, cool to warm
DIM_EDGE, BRIGHT_EDGE = "#4a535a", "#eef2f4"  # dim end still shows on a dark card


def _track(left: str, right: str) -> str:
    """The app's own slider (theme.py: a 6 px track, v1_controls' knob picture) with the track colored as Control
    Center's: cool to warm, or dim to bright. A slider's own style sheet replaces the pop-up's rules for it, so the
    brand's knob is named here again (user 2026-12-20: the knob didn't follow the brand)."""
    return ("QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: qlineargradient("
            f"x1:0, y1:0, x2:1, y2:0, stop:0 {left}, stop:1 {right}); }}"
            "QSlider::sub-page:horizontal, QSlider::add-page:horizontal { background: transparent; }"
            + theme.v1_controls())


class _Ears(QObject):
    heard = Signal(str)  # a light answered (or didn't), from the worker thread
    found = Signal(list, list)  # Find Lights / Add finished: the lights found, the bridges and panels to pair
    paired = Signal(object, list, str)  # a Pair finished: (what was paired, its lights, a note when it wasn't)


class LightRow(QWidget):
    """One light: name, what it's doing, on/off; temperature and brightness sliders under it."""

    def __init__(self, light: key_lights.Light, window: LightsWindow):
        super().__init__()
        self.light_id, self.lights_window = light.id, window
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 12, 20, 14)  # (0.8 flat) a lined row edge to edge, as the Seeds rows
        box.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.switch = Switch()
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.setAccessibleName(tr("{name} on", name=light.name))
        self.switch.toggled.connect(self._switched)
        top.addWidget(self.switch)
        self.name = pop_look.text(literal(light.name), pop_look.NAME, wrap=False)
        from sprigcast.light_kinds import kind_of

        self.name.setToolTip(tr(kind_of(light).LABEL))
        top.addWidget(self.name)
        self.note = pop_look.text("", pop_look.NOTE, wrap=False)
        top.addWidget(self.note)
        top.addStretch(1)
        from sprigcast.app.card_style import menu_button

        more = menu_button(tr("Rename or remove this light"))  # the violet More disc, white dots (colour sheet)
        more.setAccessibleName(tr("More for {name}", name=light.name))
        more.clicked.connect(lambda: self._more(more))
        top.addWidget(more)
        box.addLayout(top)

        # kelvin, drawn the other way round: cool on the left, warm on the right, as Control Center
        self.kelvin = self._slider(box, "Temperature", light.warm_k, light.cool_k, COOL_EDGE, WARM_EDGE)
        self.kelvin.setInvertedAppearance(True)
        self.kelvin.setInvertedControls(True)
        self.kelvin.setSingleStep(50)
        self.kelvin.setPageStep(500)
        self.kelvin.setToolTip(tr("Cooler to the left, warmer to the right ({warm}-{cool} K)",
                                  warm=light.warm_k, cool=light.cool_k))
        self.kelvin_text = self._value_box(self.kelvin, "K")
        self.brightness = self._slider(box, "Brightness", key_lights.min_brightness(light), 100, DIM_EDGE,
                                       BRIGHT_EDGE)
        self.brightness_text = self._value_box(self.brightness, "%")
        self.swatches: dict[str, QPushButton] = {}
        from sprigcast.light_kinds import can_color

        if can_color(light):
            self._swatch_row(box)
        self.kelvin.valueChanged.connect(self._kelvin_moved)
        self.brightness.valueChanged.connect(self._brightness_moved)
        self._filling = False
        self.show_state()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        p.setPen(QColor(theme.PANE_LINE))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        p.end()

    def _slider(self, box: QVBoxLayout, words: str, low: int, high: int, left: str, right: str) -> QSlider:
        row = QHBoxLayout()
        row.setSpacing(10)
        label = pop_look.text(tr(words), pop_look.NOTE, wrap=False)
        label.setFixedWidth(LABEL_W)
        row.addWidget(label)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setStyleSheet(_track(left, right))
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        slider.setAccessibleName(tr(words))
        slider.setMinimumWidth(200)
        slider.setFixedHeight(28)  # the round knob (18 px) sits whole above and below its 8 px track
        row.addWidget(slider, 1)
        box.addLayout(row)
        self._last_row = row
        return slider

    def _swatch_row(self, box: QVBoxLayout) -> None:
        """Color: White, the common colors, and + for any other (a color light only)."""
        row = QHBoxLayout()
        row.setSpacing(6)
        label = pop_look.text(tr("Color"), pop_look.NOTE, wrap=False)
        label.setFixedWidth(LABEL_W)
        row.addWidget(label)
        for color, name in SWATCHES:
            dot = QPushButton()
            dot.setCheckable(True)
            dot.setFixedSize(26, 26)
            dot.setCursor(Qt.CursorShape.PointingHandCursor)
            dot.setToolTip(tr(name))
            dot.setAccessibleName(tr(name))
            dot.setAutoDefault(False)
            fill = color or "#f4f1e6"
            dot.setStyleSheet(f"QPushButton {{ background: {fill}; border: 2px solid {theme.EDGE}; border-radius: 13px;"
                              " padding: 0; min-width: 22px; min-height: 22px; }"
                              f"QPushButton:checked {{ border: 3px solid {theme.ACCENT}; }}"
                              f"QPushButton:focus {{ border-color: {theme.ACCENT}; }}")
            dot.clicked.connect(lambda _=False, c=color: self._color(c))
            row.addWidget(dot)
            self.swatches[color] = dot
        more = QPushButton("+")
        more.setFixedSize(26, 26)
        more.setToolTip(tr("Any color…"))
        more.setAccessibleName(tr("Any color"))
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setAutoDefault(False)
        more.setStyleSheet(f"QPushButton {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-weight: 800;"
                           f" border: 2px solid {theme.EDGE}; border-radius: 13px; padding: 0; min-width: 22px;"
                           f" min-height: 22px; }} QPushButton:hover, QPushButton:focus {{ border-color: {theme.ACCENT}; }}")
        more.clicked.connect(self._pick_color)
        row.addWidget(more)
        row.addStretch(1)
        box.addLayout(row)

    def _color(self, color: str) -> None:
        if color:
            key_lights.change(self.light_id, on=True, color=color)
        else:
            st = key_lights.known(self.light_id)
            key_lights.change(self.light_id, kelvin=st.kelvin if st else 4800)
        self._mark(color)

    def _pick_color(self) -> None:
        from sprigcast.app.color_picker import pick_color

        st = key_lights.known(self.light_id)
        # (Petal, build 16 row 30) SprigCast's own Color pop-up, not the computer's color window; a light has no
        # see-through, so no alpha
        picked = pick_color(st.color if st and st.color else "#ff0000", self.lights_window, tt("Light Color"),
                            alpha=False)
        if picked.isValid():
            self._color(picked.name())

    def _mark(self, color: str) -> None:
        for value, dot in self.swatches.items():
            dot.setChecked(value == color)

    def _value_box(self, slider: QSlider, unit: str):
        """(0.8 flat, Petal set 15-b) a number box beside the slider, its unit outside it; typing a number and
        pressing Enter moves the slider (and so the light)."""
        from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox

        from sprigcast.app.leaf_pops import NUMBER_STYLE

        number = QSpinBox()
        number.setRange(slider.minimum(), slider.maximum())
        number.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        number.setKeyboardTracking(False)
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        number.setStyleSheet(NUMBER_STYLE.replace("padding: 6px 4px;", "padding: 3px 4px;"))
        number.setFixedSize(68, 32)
        number.setAccessibleName(slider.accessibleName())
        number.valueChanged.connect(lambda v: slider.setValue(v) if not getattr(self, "_filling", True) else None)
        self._last_row.addWidget(number)
        words = pop_look.text(unit, pop_look.NOTE, wrap=False)
        words.setFixedWidth(16)
        self._last_row.addWidget(words)
        return number

    def _say(self, box, value: int) -> None:
        box.blockSignals(True)
        box.setValue(value)
        box.blockSignals(False)

    def held(self) -> bool:
        """Whether a slider is being dragged: nothing moves it then."""
        return self.kelvin.isSliderDown() or self.brightness.isSliderDown()

    def show_state(self) -> None:
        if self.held():
            return
        st = key_lights.known(self.light_id)
        answered = key_lights.reachable(self.light_id)
        self._filling = True
        try:
            if st is not None:
                self.switch.setChecked(st.on)
                self.kelvin.setValue(st.kelvin)
                self.brightness.setValue(st.brightness)
                # (Dew, build 18, F7; Petal) a light said 8300 K, past what it can do: the number is the slider's, which
                # keeps to the light's own range
                if st.kelvin != self.kelvin.value() and not getattr(self, "_told_range", False):
                    self._told_range = True
                    log.info("lights: %s reported %d K, outside its %d-%d K; shown as %d K", self.light_id, st.kelvin,
                             self.kelvin.minimum(), self.kelvin.maximum(), self.kelvin.value())
                self._say(self.kelvin_text, self.kelvin.value())
                self._say(self.brightness_text, st.brightness)
                self._mark(st.color)
        finally:
            self._filling = False
        if answered is False:
            self.note.setText(tr("Not answering: is it on and on your Wi-Fi?"))
        elif st is None:
            self.note.setText(tr("Asking…"))
        else:
            self.note.setText("" if st.on else tr("Off"))
        for widget in (self.switch, self.kelvin, self.brightness, self.kelvin_text, self.brightness_text,
                       *self.swatches.values()):
            widget.setEnabled(st is not None)

    def _switched(self, on: bool) -> None:
        if not self._filling:
            key_lights.change(self.light_id, on=on)
            self.note.setText("" if on else tr("Off"))

    def _kelvin_moved(self, kelvin: int) -> None:
        kelvin = round(kelvin / 50) * 50
        self._say(self.kelvin_text, kelvin)
        if not self._filling:
            key_lights.change(self.light_id, kelvin=kelvin)

    def _brightness_moved(self, value: int) -> None:
        self._say(self.brightness_text, value)
        if not self._filling:
            key_lights.change(self.light_id, brightness=value)

    def _more(self, button: QPushButton) -> None:
        # (user 2026-12-21: the menu's background was see-through) owned by the window, not the row: the row's card
        # clears backgrounds for what's inside it, and a menu inside it took that too
        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", self.lights_window)  # (Petal, build 16 row 22) the shared menu: line icons, a red Remove
        menu.addAction(tt("Rename…")).triggered.connect(lambda: QTimer.singleShot(0, self, self._rename))
        # after the menu has closed: the row (the menu's owner) goes with the light
        danger(menu.addAction(tt("Remove"))).triggered.connect(
            lambda: QTimer.singleShot(0, lambda lid=self.light_id: key_lights.remove_light(lid)))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def _rename(self) -> None:
        from sprigcast.app import card

        found = key_lights.light(self.light_id)
        if found is None:
            return
        name, ok = card.ask_text(self.lights_window, tt("Rename Light"), tt("Name"), found.name, tt("Rename"))
        if ok and name.strip():
            key_lights.rename_light(self.light_id, name)


class LightsWindow(CardDialog):
    def __init__(self, parent: QWidget | None = None, fill: bool = True):
        super().__init__(tt("Lights"), parent, width=560)
        self._base_w = 560 - 40  # the card's own width; it grows when what's in it needs more (_fit_width)
        self.add_close("pack:bulb", theme.ACCENT)
        self.ears = _Ears()
        self.ears.heard.connect(self._heard)
        self.ears.found.connect(self._found)
        self.ears.paired.connect(self._paired)
        self.rows: dict[str, LightRow] = {}

        self.lights_box = self.section("Your Lights")
        self.empty = pop_look.text(tr("No lights yet. Find Lights looks on your Wi-Fi for them. Lights show "
                                      "around SprigCast only once you add one."), pop_look.NOTE)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(0)
        self.lights_box.addLayout(self.list_box)

        self.lights_frame = self.lights_box.parentWidget()
        add = self.section("Add Lights")
        self.add_frame = add.parentWidget()
        add.addWidget(self.empty)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.find_button = pop_look.button("Find Lights")
        # (Lichen, 0.7 build 1) Elgato's Control Center is Windows and Mac only: Linux gets plain words
        control_center = sys.platform in ("win32", "darwin")
        self.find_button.setToolTip(tr("Look on your Wi-Fi for lights, as Control Center does") if control_center
                                    else tr("Look on your Wi-Fi for lights"))
        self.find_button.setAutoDefault(False)
        self.find_button.clicked.connect(self._find)
        row.addWidget(self.find_button)
        self.address = self.line_edit("Or type its address")
        self.address.setToolTip(tr("Like 192.168.1.40. Control Center shows it in the light's settings")
                                if control_center else
                                tr("Like 192.168.1.40. Your router's list of devices shows it"))
        self.address.returnPressed.connect(self._add_address)
        row.addWidget(self.address, 1)
        self.add_button = pop_look.button("Add", pop_look.GO_PILL)
        self.add_button.setAutoDefault(False)
        self.add_button.clicked.connect(self._add_address)
        row.addWidget(self.add_button)
        add.addLayout(row)
        self.add_note = pop_look.text("", pop_look.NOTE)
        self.add_note.hide()
        add.addWidget(self.add_note)
        self.pair_box = QVBoxLayout()
        self.pair_box.setSpacing(8)
        add.addLayout(self.pair_box)
        self.pair_rows: list[QWidget] = []
        add.addWidget(pop_look.text(tr("Works with Elgato, Philips Hue, LIFX, Govee, Nanoleaf, WiZ and Yeelight, all on "
                                       "your Wi-Fi with no account. Govee and Yeelight: turn on LAN Control in their "
                                       "app first."), pop_look.NOTE))

        self.rules_frame_box = self.section("Automatic Changes")
        self.rules_frame = self.rules_frame_box.parentWidget()
        self.rule_boxes = {}
        for key, words in ((key_lights.LIVE, "When You Go Live"), (key_lights.END, "When the Stream Ends")):
            line = QHBoxLayout()
            name = pop_look.text(tr(words), pop_look.NAME, wrap=False)
            name.setMinimumWidth(name.sizeHint().width())  # its whole name, in every language
            line.addWidget(name)
            box = combo(14)
            for value, label in RULE_CHOICES:
                box.addItem(tr(label), value)
            box.setToolTip(tr("“As They Are Now” keeps each light's on/off, temperature and brightness as set above"))
            box.activated.connect(lambda _i, k=key, b=box: self._rule_picked(k, b))
            line.addWidget(box, 1)
            self.rules_frame_box.addLayout(line)
            self.rule_boxes[key] = box
        # (user 2026-12-22 "how to trigger the lights for blooms") every bloom's rule here too, one bloom at a time
        self.bloom_row = QWidget()
        line = QHBoxLayout(self.bloom_row)
        line.setContentsMargins(0, 0, 0, 0)
        self.bloom_box = combo(12)
        self.bloom_box.setFixedWidth(310)  # room for a long name with its canvas
        self.bloom_box.setToolTip(tr("A bloom, and what your lights do when it goes on air. ● has a rule"))
        self.bloom_box.setAccessibleName(tr("Bloom"))
        self.bloom_box.activated.connect(lambda _i: self._show_bloom_rule())
        line.addWidget(self.bloom_box)
        self.bloom_do = combo(12)
        for value, label in RULE_CHOICES:
            self.bloom_do.addItem(tr(label), value)
        self.bloom_do.setAccessibleName(tr("What your lights do in this bloom"))
        self.bloom_do.activated.connect(lambda _i: self._rule_picked(self.bloom_box.currentData(), self.bloom_do))
        line.addWidget(self.bloom_do, 1)
        self.rules_frame_box.addWidget(self.bloom_row)
        self.rule_note = pop_look.text("", pop_look.NOTE)
        self.rule_note.hide()
        self.rules_frame_box.addWidget(self.rule_note)
        self.rules_frame_box.addWidget(pop_look.text(
            tr("Also in Build, by right-clicking a bloom, then Lights. Hotkeys for your lights are in Settings › Hotkeys."),
            pop_look.NOTE))

        self.viewers = ViewersPage(self)
        self.viewers_frame = self.viewers.frame

        # (user 2026-12-20 "it does not look like one long page") one card at a time, under pill tabs on the
        # title's line, as Rewards and Chat Bot: Your Lights | Add Lights | Rules | Viewers
        from sprigcast.app.media_dialog import Choice

        self.tabs = Choice(PAGES, "lights", pill=True, stretch=False)
        self.tabs.layout().setContentsMargins(4, 4, 4, 4)
        for chip in self.tabs.group.buttons():
            chip.setMinimumHeight(30)
        self.tabs.group.idClicked.connect(lambda i: self.show_page(PAGES[i][0]))
        title = self.body.itemAt(0).layout()
        title.insertSpacing(2, 14)
        title.insertWidget(3, self.tabs)
        self.page = "lights"

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        done = pop_look.button("Done", pop_look.CLOSE_PILL)
        done.clicked.connect(self.accept)
        buttons.addWidget(done)
        self.body.addLayout(buttons)

        # (Dew, 0.7 build 3) the lights as they are, also when Control Center changes them while this is open
        self.looks = 0
        self.look_timer = QTimer(self)
        self.look_timer.setInterval(LOOK_MS)
        self.look_timer.timeout.connect(self._look)
        key_lights.on_heard(self._heard_from_worker)
        key_lights.on_changed(self.refresh)
        self.destroyed.connect(lambda: (key_lights.forget_heard(self._heard_from_worker),
                                        key_lights.forget_listener(self.refresh)))
        if fill:
            self.refresh()

    # what a light said, from the worker thread: over to the window's thread
    def _heard_from_worker(self, light_id: str, _state) -> None:
        self.ears.heard.emit(light_id)

    def _heard(self, light_id: str) -> None:
        row = self.rows.get(light_id)
        if row is not None:
            row.show_state()

    def refresh(self) -> None:
        """Rows for the lights added (made again only when the list changed), and the rules."""
        items = key_lights.lights()
        ids = [x.id for x in items]
        if ids != list(self.rows):
            for row in self.rows.values():
                self.list_box.removeWidget(row)
                row.deleteLater()
            self.rows = {}
            for x in items:
                row = LightRow(x, self)
                self.rows[x.id] = row
                self.list_box.addWidget(row)
        else:
            for x in items:
                self.rows[x.id].name.setText(literal(x.name))
        self.empty.setVisible(not items)
        # (user 2026-12-20) nothing about lights until one is added: no tabs then, just Add Lights
        self.tabs.setVisible(bool(items))
        self.show_page(self.page if items else "add")
        for key, box in self.rule_boxes.items():
            box.setCurrentIndex(max(0, box.findData(key_lights.rule(key) or "")))
        self._fill_blooms()
        self.viewers.fill()

    def _fill_blooms(self) -> None:
        """The open garden's blooms, those with a rule marked; the one picked stays picked."""
        blooms = key_lights.blooms()
        picked = self.bloom_box.currentData()
        self.bloom_box.clear()
        for key, name in blooms:
            self.bloom_box.addItem(literal(f"● {name}" if key_lights.rule(key) else name), key)
        keys = [key for key, _name in blooms]
        if picked not in keys:  # the first with a rule, else the first
            picked = next((key for key in keys if key_lights.rule(key)), keys[0] if keys else None)
        self.bloom_box.setCurrentIndex(self.bloom_box.findData(picked) if picked else -1)
        self.bloom_row.setVisible(bool(blooms))
        self._show_bloom_rule()

    def _show_bloom_rule(self) -> None:
        self.bloom_do.setCurrentIndex(max(0, self.bloom_do.findData(key_lights.rule(self.bloom_box.currentData())
                                                                    or "")))

    def show_page(self, page: str) -> None:
        if key_lights.has_lights():
            self.page = page
        frames = {"lights": self.lights_frame, "add": self.add_frame, "rules": self.rules_frame,
                  "viewers": self.viewers_frame}
        for name, frame in frames.items():
            frame.setVisible(name == page)
        self.tabs.group.button([p for p, _ in PAGES].index(page)).setChecked(True)
        self._fit_width()

    def _fit_width(self) -> None:
        """(user 2026-12-21 on the PC: tabs, Kelvin numbers and Done cut off at the right) the card is as wide as its
        widest line needs, measured with this computer's own fonts and text size, up to what the screen has."""
        inner = self._scroll.widget()
        if inner is None:
            return
        inner.layout().activate()
        chrome = self._card.width() - self._scroll.viewport().width() if self._card.width() > 0 else 4
        need = max(self._base_w, inner.minimumSizeHint().width() + max(4, chrome))
        screen = (self.screen() or QApplication.primaryScreen())
        if screen is not None:
            need = min(need, screen.availableGeometry().width() - 60)
        if need > self._card.width() or self._card.width() > self._base_w and need < self._card.width() - 200:
            self._card.setFixedWidth(need)  # grows for a wider tab and stays, so the tabs don't jump about


    def _rule_picked(self, key: str, box) -> None:
        do = box.currentData() or None
        done = key_lights.set_rule(key, do) if key in (key_lights.LIVE, key_lights.END) \
            else key_lights.set_bloom_rule(key, do)
        if not done:
            box.setCurrentIndex(max(0, box.findData(key_lights.rule(key) or "")))
            self.rule_note.setText(tr("No light has answered yet, so there's nothing to keep. Check they're on, "
                                      "then try again."))
        self.rule_note.setVisible(not done)

    def _say(self, words: str) -> None:
        self.add_note.setText(words)
        self.add_note.setVisible(bool(words))

    def _busy(self, busy: bool) -> None:
        self.find_button.setEnabled(not busy)
        self.add_button.setEnabled(not busy)

    def _find(self) -> None:
        self._busy(True)
        self._say(tr("Looking on your Wi-Fi…"))
        threading.Thread(target=lambda: self.ears.found.emit(*key_lights.find()), name="lights-find",
                         daemon=True).start()

    def _add_address(self) -> None:
        text = self.address.text().strip()
        if not text:
            return
        self._busy(True)
        self._say(tr("Asking {address}…", address=text))

        def job():
            who = key_lights.probe(text)
            self.ears.found.emit([who] if who is not None else [], [])

        threading.Thread(target=job, name="lights-add", daemon=True).start()

    def _found(self, found: list, pairables: list) -> None:
        self._busy(False)
        self._show_pairables(pairables)
        if not found and not pairables:
            self._say(tr("No light answered. Check it's on and on the same Wi-Fi as this computer. Govee and "
                         "Yeelight need LAN Control turned on in their app."))
            return
        before = {x.id for x in key_lights.lights()}
        for who in found:
            key_lights.add_light(who)
        new = [who for who in found if who.id not in before]
        self.address.clear()
        if new:
            self._say(tr("Added: {names}", names=", ".join(literal(w.name) for w in new)))
            self.show_page("lights")
        elif found:
            self._say(tr("Your lights are all here already."))
        else:
            self._say("")
        key_lights.read_all()

    def _show_pairables(self, pairables: list) -> None:
        """A row for each Hue Bridge or Nanoleaf found: what to press on it, then Pair."""
        for row in self.pair_rows:
            self.pair_box.removeWidget(row)
            row.deleteLater()
        self.pair_rows = []
        for found in pairables:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(10)
            words = QVBoxLayout()
            words.setSpacing(2)
            words.addWidget(pop_look.text(literal(found.name), pop_look.NAME, wrap=False))
            note = pop_look.text(tr(found.how), pop_look.NOTE)
            words.addWidget(note)
            line.addLayout(words, 1)
            go = pop_look.button("Pair", pop_look.GO_PILL)
            go.setAutoDefault(False)
            go.clicked.connect(lambda _=False, f=found, b=go, n=note: self._pair(f, b, n))
            line.addWidget(go)
            self.pair_box.addWidget(row)
            self.pair_rows.append(row)

    def _pair(self, found, button, note) -> None:
        button.setEnabled(False)
        note.setText(tr("Pairing…"))
        self._pair_widgets = getattr(self, "_pair_widgets", {})
        self._pair_widgets[id(found)] = (button, note)

        def job():
            try:
                self.ears.paired.emit(found, key_lights.pair(found), "")
            except key_lights.NotReady as exc:
                self.ears.paired.emit(found, [], str(exc))
            except Exception:  # noqa: BLE001
                self.ears.paired.emit(found, [], "It didn't answer. Check it's on, then try again")

        threading.Thread(target=job, name="lights-pair", daemon=True).start()

    def _paired(self, found, lights: list, problem: str) -> None:
        button, note = self._pair_widgets.pop(id(found), (None, None))
        if button is not None:
            try:
                button.setEnabled(True)
                note.setText(tr(problem) if problem else "")
            except RuntimeError:  # its row went with a new Find
                pass
        if problem:
            return
        for who in lights:
            key_lights.add_light(who)
        self._show_pairables([])
        if lights:
            self.show_page("lights")
        self._say(tr("Added: {names}", names=", ".join(literal(w.name) for w in lights)) if lights else
                  tr("Paired, but it has no lights that dim yet."))
        key_lights.read_all()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.WindowActivate:
            self._fill_blooms()  # a bloom added, renamed or removed since, or another garden
            key_lights.read_all()  # what each is doing now (someone may have used Control Center)
        return super().event(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        key_lights.read_all()
        self.look_timer.start()
        self._fit_width()

    def hideEvent(self, event) -> None:
        self.look_timer.stop()
        super().hideEvent(event)

    def _look(self) -> None:
        """Every few seconds while Your Lights shows. A light that doesn't answer is asked less often: waiting for it
        holds up the others."""
        self.looks += 1
        if self.page != "lights" or self.isMinimized():
            return
        for light_id, row in self.rows.items():
            if not row.held() and (key_lights.reachable(light_id) is not False or self.looks % LOOK_LESS == 0):
                key_lights.read(light_id)


class ViewersPage:
    """Viewers: chat's !light and a reward they type into change the lights' color (light_viewers.py)."""

    def __init__(self, window: LightsWindow):
        from sprigcast.app.chat_bot_window import PlaceChips
        from sprigcast.app.leaf_pops import _number

        self.window = window
        self._filling = False
        box = window.section("Viewers Change Colors")
        self.frame = box.parentWidget()
        top = QHBoxLayout()
        top.setSpacing(10)
        self.on = Switch()
        self.on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on.setAccessibleName(tr("Let viewers change the lights"))
        self.on.toggled.connect(lambda v: self._save(on=v))
        top.addWidget(self.on)
        top.addWidget(pop_look.text(tr("Let Viewers Change Them"), pop_look.NAME, wrap=False))
        top.addStretch(1)
        box.addLayout(top)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(2, 1)
        at = [0]

        def line(words: str, *widgets, tip: str = "") -> None:
            label = pop_look.text(tr(words), pop_look.NOTE, wrap=False)
            label.setToolTip(tr(tip) if tip else "")
            grid.addWidget(label, at[0], 0)
            holder = QHBoxLayout()
            holder.setSpacing(8)
            for widget in widgets:
                if isinstance(widget, str):
                    holder.addWidget(pop_look.text(tr(widget), pop_look.NOTE, wrap=False))
                else:
                    holder.addWidget(widget)
            holder.addStretch(1)
            grid.addLayout(holder, at[0], 1, 1, 2)
            at[0] += 1

        self.chat = Switch()
        self.chat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chat.setAccessibleName(tr("Chat command on"))
        self.chat.toggled.connect(lambda v: self._save(chat=v))
        self.word = window.line_edit("light")
        self.word.setFixedWidth(120)
        self.word.setToolTip(tr("What viewers type first: !light purple"))
        self.word.editingFinished.connect(lambda: self._save(word=self.word.text()))
        self.places = PlaceChips((), on_change=lambda: self._save(places=self.places.places()))
        tiktok = self.places.chips.pop("tiktok", None)
        if tiktok is not None:
            tiktok.hide()
        line("Chat Command", self.chat, pop_look.text("!", pop_look.NAME, wrap=False), self.word, self.places)

        self.who = combo(10)
        for value, name in WHO_NAMES:
            self.who.addItem(tr(name), value)
        from sprigcast.app.card import snug_combo

        snug_combo(self.who)
        self.who.activated.connect(lambda _i: self._save(who=self.who.currentData()))
        line("Who", self.who, tip="Who may use the chat command")

        self.wait_all = _number(10, 0, 3600)
        self.wait_all.setToolTip(tr("Seconds before anyone can change them again"))
        self.wait_all.valueChanged.connect(lambda v: self._save(cooldown_s=v))
        self.wait_one = _number(60, 0, 3600)
        self.wait_one.setToolTip(tr("Seconds before the same viewer can change them again"))
        self.wait_one.valueChanged.connect(lambda v: self._save(viewer_cooldown_s=v))
        line("Waits", tr("Everyone"), self.wait_all, "s", tr("Each Viewer"), self.wait_one, "s")

        from sprigcast.app import platform_logos

        from sprigcast.app import shown_places

        gone = shown_places.hidden()
        rewards = []
        for place, name in (("twitch", "Twitch"), ("kick", "Kick")):
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(place, 24))
            mark.setToolTip(tr(name))
            mark.setStyleSheet("background: transparent;")
            box_ = combo(10)
            box_.setFixedWidth(150)
            box_.setToolTip(tr("{place}: a reward that asks viewers for text, made in Tools › Chat › Rewards", place=tr(name)))
            box_.activated.connect(lambda _i, b=box_, k=f"{place}_reward": self._save(**{k: b.currentData()}))
            rewards += [mark, box_]
            if place in gone:  # (only hidden: setHidden(False) before it's in its line showed it as a window of
                mark.hide()  # its own, build 15)
                box_.hide()
        self.twitch_reward, self.kick_reward = rewards[1], rewards[3]
        line("Rewards", *rewards, tip="A reward viewers type a color into (Tools › Chat › Rewards: turn on Viewer Types Text)")

        self.which = QGridLayout()  # two to a line: long names never widen the card
        self.which.setHorizontalSpacing(6)
        self.which.setVerticalSpacing(6)
        self.which_pills: dict[str, QPushButton] = {}
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(self.which)
        self.which.setContentsMargins(0, 0, 0, 0)
        line("Lights", holder, tip="None picked: every light")

        self.back = _number(0, 0, 3600)
        self.back.setToolTip(tr("Put the lights back as they were after this many seconds. 0: they stay"))
        self.back.valueChanged.connect(lambda v: self._save(back_s=v))
        self.only_live = Switch()
        self.only_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.only_live.setAccessibleName(tr("Only while live"))
        self.only_live.toggled.connect(lambda v: self._save(only_live=v))
        line("Go Back After", self.back, "s", tr("Only While Live"), self.only_live)
        box.addLayout(grid)
        self.white_note = pop_look.text("", pop_look.NOTE)
        box.addWidget(self.white_note)
        self.how = pop_look.text("", pop_look.NOTE)
        box.addWidget(self.how)
        self.grid = grid

    def fill(self) -> None:
        from sprigcast import community
        from sprigcast.light_kinds import can_color

        s = light_viewers.settings()
        self._filling = True
        try:
            self.on.setChecked(s["on"])
            self.chat.setChecked(s["chat"])
            self.word.setText(s["word"])
            self.places.set_places(s["places"])
            self.who.setCurrentIndex(max(0, self.who.findData(s["who"])))
            self.wait_all.setValue(s["cooldown_s"])
            self.wait_one.setValue(s["viewer_cooldown_s"])
            self.back.setValue(s["back_s"])
            self.only_live.setChecked(s["only_live"])
            for box, place, key in ((self.twitch_reward, "twitch", "twitch_reward"),
                                    (self.kick_reward, "kick", "kick_reward")):
                box.clear()
                for value, title in community.reward_choices(place):
                    box.addItem(literal(title) if value else tr(title), value)
                if s[key] and box.findData(s[key]) < 0:
                    box.addItem(tr("A reward not found"), s[key])
                box.setCurrentIndex(max(0, box.findData(s[key])))
            items = key_lights.lights()
            if [x.id for x in items] != list(self.which_pills):
                from sprigcast.app.recording_dialog import pick_pill

                for pill in self.which_pills.values():
                    self.which.removeWidget(pill)
                    pill.hide()  # gone at once, not a stray box until it's deleted
                    pill.deleteLater()
                self.which_pills = {}
                for n, x in enumerate(items):
                    pill = pick_pill(literal(x.name))
                    pill.setAutoDefault(False)
                    pill.toggled.connect(lambda _v: self._save(lights=[i for i, p in self.which_pills.items()
                                                                       if p.isChecked()]))
                    self.which.addWidget(pill, n // 2, n % 2)
                    self.which_pills[x.id] = pill
            for light_id, pill in self.which_pills.items():
                pill.setChecked(light_id in s["lights"])
            white = [x.name for x in light_viewers.targets(s) if not can_color(x)]
            self.white_note.setText(tr("White only (warm, cool, 4000K): {names}",
                                       names=", ".join(literal(n) for n in white)) if white else "")
            self.how.setText(tr("Viewers type !{word} purple, #ff8800 or warm. Not a color: points back.",
                                word=s["word"]) if light_viewers.shows_color(s) else
                             tr("Viewers type !{word} warm, cool or 4000K. Anything else: points back.",
                                word=s["word"]))
            self.white_note.setVisible(bool(white))
        finally:
            self._filling = False
        self._enable(s["on"])

    def _enable(self, on: bool) -> None:
        for row in range(self.grid.rowCount()):
            for col in range(self.grid.columnCount()):
                item = self.grid.itemAtPosition(row, col)
                if item is not None and item.widget() is not None:
                    item.widget().setEnabled(on)
                elif item is not None and item.layout() is not None:
                    _enable_layout(item.layout(), on)

    def _save(self, **changes) -> None:
        if self._filling:
            return
        light_viewers.set_settings(**changes)
        if "on" in changes:
            self._enable(bool(changes["on"]))
        if "word" in changes:
            self.word.setText(light_viewers.settings()["word"])


def _enable_layout(layout, on: bool) -> None:
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is not None:
            item.widget().setEnabled(on)
        elif item.layout() is not None:
            _enable_layout(item.layout(), on)


def open_lights(window) -> LightsWindow:
    """Tools > Brand Kit > Lights: one window, left open beside the app (not modal)."""
    card = getattr(window, "_lights_window", None)
    if card is None:
        card = window._lights_window = LightsWindow(window)
        # (Hemlock 2026-12-23) gone once closed, with its pop-ups: a hidden window and 7 frames stayed behind
        card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        card.destroyed.connect(lambda *_: setattr(window, "_lights_window", None))
    card.show()
    card.raise_()
    card.activateWindow()
    return card


def fill_bloom_menu(menu: QMenu, bloom_id: str, window) -> None:
    """A bloom's right-click > Lights (only shown when a light is added): what its lights do when it goes on air."""
    key = key_lights.bloom_key(bloom_id)  # (this garden's bloom: ids repeat from garden to garden)
    now = key_lights.rule(key)
    group = []
    # (Dew, PC build 14) the rules' own words, as the Lights window says them: the menu is already under Lights
    words = dict(RULE_CHOICES)
    for value, label in ((key_lights.USE, words[key_lights.USE]), (key_lights.ON, words[key_lights.ON]),
                         (key_lights.OFF, words[key_lights.OFF]), (None, words[""])):
        action = menu.addAction(tt(label))
        action.setCheckable(True)
        action.setChecked(now == value)
        if value == key_lights.USE:
            action.setToolTip(tr("When this bloom goes on air, each light goes back to how it is right now"))
            if not any(key_lights.known(x.id) for x in key_lights.lights()):
                action.setEnabled(False)
                action.setToolTip(tr("No light has answered yet: check they're on, in Tools › Brand Kit › Lights"))
        action.triggered.connect(lambda _=False, v=value: key_lights.set_bloom_rule(key, v))
        group.append(action)
    menu.setToolTipsVisible(True)
    menu.aboutToShow.connect(key_lights.read_all)  # "As They Are Now" is how they are now, whatever changed them
    menu.addSeparator()
    menu.addAction(tt("Open Lights…")).triggered.connect(
        lambda: QTimer.singleShot(0, window, lambda: open_lights(window)))
