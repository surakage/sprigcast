"""Small faults in the plugins' settings (Petal's overnight check, 2027-01-02)."""

import sys

import pytest

pytest.importorskip("PySide6.QtWidgets")

from test_plugin_steps import _plugin  # noqa: E402


def _open(name):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import Source

    mod = _plugin(name)
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and c.__module__ == mod.__name__
               and issubclass(c, Source) and getattr(c, "steps", None) and c.defaults)
    return SettingsDialog(cls.label, dict(cls.defaults), dict(cls.defaults), None, cls=cls)


def test_a_hidden_colour_keeps_no_place():
    from PySide6.QtWidgets import QApplication, QGridLayout, QWidget

    from sprigcast.app import plugin_steps

    QApplication.instance() or QApplication([])
    holder = QWidget()
    grid, cells = QGridLayout(holder), [QWidget(holder) for _ in range(3)]
    watch = plugin_steps._GroupWatch(holder, cells, lambda: plugin_steps._two_across(grid, cells))
    for cell in cells:
        cell.installEventFilter(watch)
        cell.show()

    def places():
        return [grid.getItemPosition(grid.indexOf(c))[:2] for c in cells]

    assert places() == [(0, 0), (0, 1), (1, 0)]
    cells[0].hide()
    assert places()[1:] == [(0, 0), (0, 1)]
    cells[0].show()
    assert places() == [(0, 0), (0, 1), (1, 0)]


def test_a_press_just_beside_a_small_button_is_a_press_on_it():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

    from sprigcast.app.press_room import LEAST, give_room

    QApplication.instance() or QApplication([])
    row = QWidget()
    line = QHBoxLayout(row)
    small, beside = QPushButton(), QPushButton()
    small.setStyleSheet("min-height: 0; padding: 0;")  # (22 high also when a test before this left the app's look on)
    small.setFixedSize(22, 22)
    line.addWidget(small)
    line.addWidget(beside)
    line.setSpacing(2)
    presses, others = [], []
    small.clicked.connect(lambda: presses.append(1))
    beside.clicked.connect(lambda: others.append(1))
    give_room(small)
    row.resize(200, 60)
    row.show()
    QApplication.processEvents()
    room = small.press_room.room
    assert room.width() >= LEAST and room.height() >= LEAST and small.width() == 22  # (the drawing as it was)
    near = small.geometry().center() + QPoint(0, 14)
    assert row.childAt(near) is room
    QTest.mouseClick(room, Qt.MouseButton.LeftButton, pos=room.mapFromParent(near))
    assert presses == [1]
    assert row.childAt(QPoint(beside.x() + 1, beside.geometry().center().y())) is beside  # its neighbour keeps its own
    small.setEnabled(False)
    QTest.mouseClick(room, Qt.MouseButton.LeftButton, pos=room.mapFromParent(near))
    assert presses == [1] and not others
    small.hide()
    assert room.isHidden()
    row.close()


@pytest.mark.parametrize("name", ["ending_cards", "break_guard", "fan_crown", "first_five", "roll_call", "sponsors",
                                  "ticker", "goal_tracker", "video_requests"])
def test_every_box_in_the_settings_has_a_name(name):
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit

    d = _open(name)
    d.name_fields()
    boxes = (QLineEdit, QPlainTextEdit, QComboBox, QAbstractSpinBox)
    unnamed = [f"{type(w).__name__} in {type(w.parentWidget()).__name__}" for kind in boxes for w in d.findChildren(kind)
               if not w.accessibleName() and not isinstance(w.parentWidget(), boxes)
               and not w.objectName().startswith("qt_")]
    d.close()
    assert not unnamed


def test_live_captions_fine_settings_are_under_advanced():
    d = _open("live_captions")
    fold = d.advanced_rows
    for key in d._cls.advanced_keys:
        assert fold.isAncestorOf(d.rows[key]), key
    for key in ("text_color", "card_color", "word_on", "word_fill"):
        assert not fold.isAncestorOf(d.rows[key]), key
    assert fold.isHidden() and d.values()["font_weight"] == d._cls.defaults["font_weight"]
    d._set("text_outline", 3)
    assert d.values()["text_outline"] == 3
    d.close()


def test_acorn_toss_chat_is_on_goals():
    steps = dict(_plugin("acorn_toss").AcornTossSource.steps)
    assert {"say_chat", "mods"} <= set(steps["Goals"]) and not {"say_chat", "mods"} & set(steps["Extras"])


def test_a_cards_second_line_wraps_before_it_is_cut():
    """(Petal, French) "Les chats s'affrontent" lost its end at the one width where its rounded length said it fits."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.step_cards import _note

    QApplication.instance() or QApplication([])
    note = _note("Les chats s'affrontent", 2)
    note.ensurePolished()
    longest = note.fontMetrics().horizontalAdvance(note.full)
    for width in range(longest - 8, longest + 9):
        assert "…" not in "".join(note.split(width)), width


def test_the_small_buttons_have_32_px_to_press():
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

    from sprigcast.app.alerts_page import AlertCard
    from sprigcast.app.step_controls import bin_button

    QApplication.instance() or QApplication([])
    page = QWidget()
    box = QVBoxLayout(page)
    card, trash = AlertCard("pack:heart", "Follow", True), bin_button()
    box.addWidget(card)
    box.addWidget(trash)
    page.show()
    QApplication.processEvents()
    for button in (card.play, trash):
        room = button.press_room.room
        assert room.width() >= 32 and room.height() >= 32
    page.close()
    d = _open("now_playing")
    d.show()
    QApplication.processEvents()
    from sprigcast.app.color_picker import Swatch

    dots = [s for s in d.findChildren(Swatch) if s.parentWidget().objectName() == "colorPill"]
    assert dots and all(s.press_room.room.width() >= 32 and s.press_room.room.height() >= 32 for s in dots)
    d.close()


def test_a_pop_up_opened_and_left_alone_tries_nothing_on_the_canvas():
    """(Dew, build 18) every default the garden never kept went to the running plugin as "changed"."""
    from sprigcast.app.source_preview import CanvasDraft
    from sprigcast.core.scene import SourceConfig

    for name in ("chat_walkers", "punishments"):
        d = _open(name)
        config = SourceConfig(id="p", kind=d._cls.kind, name="P", settings={"text_scale": 120})
        draft = CanvasDraft.__new__(CanvasDraft)
        draft.config, draft.dialog = config, d
        assert draft._choices() == {"text_scale": 120, **d.canvas_pick()}, name
        if "text_scale" in d.fields:
            d._set("text_scale", 140)
            assert draft._choices()["text_scale"] == 140
        d.close()


def test_seventy_five_seconds_is_a_minute_and_fifteen():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import TimeBoxes

    QApplication.instance() or QApplication([])
    boxes = TimeBoxes(300)
    boxes.boxes[2].lineEdit().setText("75")
    boxes.boxes[2].interpretText()
    assert boxes.value() == 375
    boxes.boxes[2].editingFinished.emit()
    assert [b.value() for b in boxes.boxes] == [0, 6, 15] and boxes.value() == 375
    boxes.setValue(10 ** 9)
    assert boxes.value() == 24 * 3600 + 59 * 60 + 59


def test_the_shortest_clip_never_passes_the_longest():
    d = _open("clip_player")
    low, high = d.fields["shortest"], d.fields["longest"]
    high.setValue(30)
    low.setValue(45)
    low.editingFinished.emit()
    assert high.value() == 45
    high.setValue(20)
    high.editingFinished.emit()
    assert low.value() == 20
    d.close()


def test_a_plugins_settings_are_named_as_its_card():
    from types import SimpleNamespace as Made

    from sprigcast.app.main_window import _plugin_title

    cls = _plugin("ad_break").AdBreakSource
    one, two = (Made(id=n, kind="ad_break", name=n, settings={}) for n in ("Ad Break", "Ads 2"))
    tall = Made(id="t", kind="ad_break", name="T Ad", settings={"follows": "Ad Break"})
    assert _plugin_title(cls, one, Made(sources=[one, tall])) == "Ad Break Countdown"
    assert _plugin_title(cls, two, Made(sources=[one, two])) == "Ad Break Countdown · Ads 2"


def test_goal_trackers_test_has_tiktok_for_goals_from_all_places():
    """(Dew, build 18) TikTok follows and subs count through TikFinity, but Test left them out."""
    gt = _plugin("goal_tracker")
    ids = [sid for sid, _l, _p in gt.GoalTrackerSource.simulations({"goal_1": "follows", "goal_1_from": "all"})]
    assert "tiktok:follow" in ids
    row = gt.simulated_rows({**gt.GoalTrackerSource.defaults, "goal_1": "follows", "goal_1_from": "all",
                             "goal_1_count": 4}, "tiktok:follow")[0]
    assert row["count"] == 5


def test_break_guard_and_ad_break_lead_to_each_other(monkeypatch):
    """(Dew, build 18, E23) two plugins about ads, and neither said the other was there."""
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

    from sprigcast.app import message

    QApplication.instance() or QApplication([])
    main = sys.modules.get("sprigcast.app.main_window")
    if main is not None:  # (a window left open by a test before this isn't the one asked)
        monkeypatch.delattr(main.MainWindow, "open_plugin_settings")
    asked, opened = [], []
    window = QWidget()
    window.open_plugin_settings = opened.append
    for stem, other, key in (("break_guard", "ad_break", "warn"), ("ad_break", "break_guard", "lead")):
        d = _open(stem)
        button = d.findChild(QPushButton, "seeAlso")
        button.click()  # nothing changed: nothing asked
        QApplication.processEvents()
        assert opened.pop() == other and not asked and not d.result()
        d = _open(stem)
        box = d.fields[key]
        box.setValue(box.value() + 15)
        monkeypatch.setattr(message, "question", lambda *_a, **_k: asked.append(1) or QMessageBox.StandardButton.Cancel)
        d.findChild(QPushButton, "seeAlso").click()
        QApplication.processEvents()
        assert asked.pop() and not opened
        monkeypatch.setattr(message, "question", lambda *_a, **_k: QMessageBox.StandardButton.Yes)
        d.findChild(QPushButton, "seeAlso").click()
        QApplication.processEvents()
        assert opened.pop() == other and d.result()
