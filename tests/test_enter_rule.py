"""(Petal, build 16) Enter in a pop-up's text box pressed an unrelated button (New Folder in Rewards, Mute in
Video, Apps in App Sound): it presses the pop-up's own default button, or nothing."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _pop(with_default: bool):
    from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.card import CardDialog

    d = CardDialog("Test")
    box, other = QLineEdit(), QPushButton("New Folder")
    d.body.addWidget(box) if hasattr(d, "body") else d.layout().addWidget(box)
    d.layout().addWidget(other)
    pressed = []
    other.clicked.connect(lambda: pressed.append("other"))
    if with_default:
        save = QPushButton("Save")
        save.setDefault(True)
        save.setProperty("enterPresses", True)
        save.clicked.connect(lambda: pressed.append("save"))
        d.layout().addWidget(save)
    d.show()
    box.setFocus()
    app.processEvents()
    return app, d, box, other, pressed


def _enter(widget):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.keyClick(widget, Qt.Key.Key_Return)


def test_enter_in_a_box_presses_nothing_without_a_default():
    app, d, box, other, pressed = _pop(False)
    try:
        _enter(box)
        assert pressed == []
    finally:
        d.close()


def test_enter_in_a_box_presses_save_and_a_focused_button_itself():
    app, d, box, other, pressed = _pop(True)
    try:
        _enter(box)
        assert pressed == ["save"]
        other.setFocus()
        app.processEvents()
        _enter(other)
        assert pressed == ["save", "other"]
    finally:
        d.close()


def test_plugin_steps_and_number_boxes_have_screen_reader_names():
    """(Petal, build 16) the steps and X, Y, W and H were read as nothing."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.inspector_fields import NumberField

    assert NumberField("", 0, 100, prefix="X").box.accessibleName() == "X"
    assert NumberField("Opacity", 0, 100).box.accessibleName() == "Opacity"


def test_a_plugins_steps_are_named_for_screen_readers(monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import Source
    from sprigcast.store import alerts

    cls = next(c for c in vars(alerts).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == alerts.__name__ and getattr(c, "defaults", None) is not None)
    d = SettingsDialog("Alerts", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    try:
        names = [b.accessibleName() for b in d.findChildren(QPushButton) if b.objectName() == "stepLine"]
        assert names and names[0].startswith("Step 1: ") and all(n for n in names)
    finally:
        d.close()


def test_holiday_effects_start_off_when_the_computer_asks_for_less_motion(monkeypatch):
    """(Petal, build 16) nothing looked at the computer's own reduce-motion setting."""
    from PySide6.QtCore import QCoreApplication, QSettings

    QCoreApplication.setOrganizationName("SprigCastTestsMotion")
    from sprigcast.app import holiday_effect as he

    QSettings().remove(he.ON_KEY)
    monkeypatch.setattr(he, "_MOTION", [True])
    assert he.chosen() == he.OFF
    monkeypatch.setattr(he, "_MOTION", [False])
    assert he.chosen() != he.OFF
    QSettings().setValue(he.ON_KEY, True)  # turned on by hand: on, whatever the computer says
    monkeypatch.setattr(he, "_MOTION", [True])
    assert he.chosen() != he.OFF
    QSettings().remove(he.ON_KEY)


def test_an_empty_windows_green_button_is_saves_light_green():
    """(Petal, build 16) the empty Sprouts window's "+ New Sprout" wore the accent's dark green in Light."""
    from sprigcast.app.card import SAVE_PILL
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.empty import EmptyState

    QApplication.instance() or QApplication([])
    state = EmptyState("Start with one of your own.", "+ New Sprout", lambda: None, green=True)
    assert state.button.styleSheet() == SAVE_PILL


def test_a_remove_question_is_red_with_keep_and_enter_keeps(monkeypatch):
    """(Petal, build 16) msgbox.question() made Yes green and Enter's, so Enter removed: go= asks with a red
    Remove beside Keep, and Enter presses Keep."""
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton

    from sprigcast.app import message

    app = QApplication.instance() or QApplication([])
    seen = {}

    def press_enter(tries=[0]):
        card = app.activeModalWidget() or next((w for w in app.topLevelWidgets()
                                                if isinstance(w, message.MessageCard) and w.isVisible()), None)
        tries[0] += 1
        if not isinstance(card, message.MessageCard) or not card.armed():  # (it ignores presses as it shows)
            if tries[0] < 20:
                QTimer.singleShot(100, press_enter)
            else:
                for w in app.topLevelWidgets():
                    w.close()
            return
        seen["words"] = [b.text() for b in card.findChildren(QPushButton)]
        seen["red"] = next(b for b in card.findChildren(QPushButton) if b.text() == "Remove").styleSheet()
        QTest.keyClick(card.focusWidget() or card, Qt.Key.Key_Return)

    QTimer.singleShot(200, press_enter)
    answer = message.question(None, "Remove Bloom", "Remove 'Gameplay'?", go="Remove")
    assert answer == message.Button.No
    assert seen["words"] == ["Keep", "Remove"]
    assert seen["red"] == message.DANGER_PILL
