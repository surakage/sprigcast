"""(user 2027-01-01, build 17) every pop-up button that removes or deletes something is red, and Enter keeps; and the
open bloom's rows wait while a pop-up asks (the "Remove 'Window Capture'?" 357 ms hold)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_a_remove_choice_is_red_and_enter_keeps():
    _app()
    from sprigcast.app import theme
    from sprigcast.app.card import ChoiceDialog

    dialog = ChoiceDialog("Remove 'Window Capture'?", "Remove From", ["Both", "Only Horizontal"], 0, None, "Remove")
    from PySide6.QtWidgets import QPushButton

    pressed = {b.text(): b for b in dialog.findChildren(QPushButton)}
    remove, cancel = pressed["Remove"], pressed["Cancel"]
    assert theme.REMOVE_PILL in remove.styleSheet()
    assert cancel.isDefault() and not remove.isDefault()


def test_a_save_stays_green():
    _app()
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app.card import SAVE_PILL, ChoiceDialog

    dialog = ChoiceDialog("Pick", "Which", ["A", "B"], 0, None, "Choose")
    choose = {b.text(): b for b in dialog.findChildren(QPushButton)}["Choose"]
    assert choose.styleSheet() == SAVE_PILL and choose.isDefault()


def test_the_open_blooms_rows_wait_while_a_pop_up_asks(monkeypatch):
    _app()
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app.main_window import MainWindow

    class Stub(QWidget):
        _kids_wait_for_popup = MainWindow._kids_wait_for_popup

    stub = Stub()
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: stub))
    stub._refresh_kids = lambda: None
    assert stub._kids_wait_for_popup()  # a pop-up is asking: later
    assert stub._kids_later.isActive()
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: None))
    assert not stub._kids_wait_for_popup()  # gone: now
